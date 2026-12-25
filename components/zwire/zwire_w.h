// Zwire W chip (DEV-908, apps/zwire/docs/two-chip-design.md): everything of the two-chip unit that touches the network.
//  - supervisor: flashes Z when its image differs, watches its HELLO and D0 heartbeat, raises D1 ("forwarding");
//  - bridge: symmetric multi-peer mesh (S14.1) with AES-128-GCM auth+encryption and boot-nonce replay protection (S1);
//    forwards radio frames between Z's data UART and up to MAX_PEERS Zwire units over UDP, and keeps the wire counters;
//  - diagnostics: Z's console lines into W's log ("[Z] ..."), shell lines to Z, serial link test, UDP echo probes.
// W forwards frames without interpreting NWK payloads. Z owns the wire, deaf, isolate and split switches.
#pragma once
#include <algorithm>
#include <atomic>
#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <string>
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_mac.h"
#include "esp_ota_ops.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "lwip/netdb.h"
#include "lwip/sockets.h"
#include <psa/crypto.h>
#include "zwire_flasher.h"
#include "zwire_link.h"

namespace zww {
static const char *const TAG = "zwire";
constexpr uint16_t PORT = 6710;
constexpr uint8_t PROTO_VER = 2;
constexpr size_t HDR_LEN = 20, TAG_LEN = 16;  // AAD: ver(1)|type(1)|node(6)|boot(8)|ctr(4); nonce = boot||ctr (12B)
constexpr uint8_t T_HELLO = 1, T_FRAME = 2, T_ACK = 3, T_PROBE = 4, T_PROBER = 5;
constexpr uint8_t HF_NEED_REPLY = 2;  // T_HELLO flags bit 0 = zl::PF_HOUSE, bit 1 = request step-3 confirmation
constexpr uint8_t F_BCAST_FRAME = 1;  // T_FRAME flags bit 0 = broadcast (no T_ACK, track echo suppression)
constexpr uint32_t LINK_TIMEOUT_MS = 6000, Z_DEAD_MS = 15000;
constexpr gpio_num_t PIN_ALIVE = GPIO_NUM_0, PIN_D1 = GPIO_NUM_1;
constexpr uart_port_t DIAG = UART_NUM_0;  // RX D8 (GPIO19), TX D9 (GPIO20)

static uint32_t now_ms() { return (uint32_t) (esp_timer_get_time() / 1000); }

// ---- state ----------------------------------------------------------------------------------------------------------
// Counters: 0 tx, 1 rx, 2 ack, 3 rt, 4 fail, 5 (Z), 6 hellos, 7 auth/ver drops, 8..15 (Z), 16..23 RTT hist,
// 24 (Z zbch), 25 wich, 26..34 probe, 35 dropped from Z, 36 dgram_rx, 37 ack_sent, 38 unicast_first,
// 39 replay/unconfirmed drops, 40 sendto_fail, 41 errno, 42 gaveup, 43 late, 44 lastlate, 45..63 (Z).
static std::atomic<uint32_t> g_stat[64], g_zstat[64];
static std::atomic<bool> g_run{false}, g_key_ok{false}, g_key_empty{false};
static std::atomic<uint32_t> g_hello_at{0}, g_edge_at{0};
static std::atomic<uint32_t> g_rx_bytes{0}, g_tx_bytes{0}, g_bps{0};
static zl::Hello g_hello;  // the last one from Z (g_hello_at = 0: none yet)
static zl::Decoder g_dec;
static char g_kids[256], g_hear[201], g_lastlog[256];
static uint8_t g_key[16];
static uint8_t g_my_node[6];
static uint64_t g_my_boot = 0;
static uint32_t g_tx_ctr = 1;
static int g_lqi = 60;
static psa_key_id_t g_key_id = 0;
static QueueHandle_t g_txq;
static SemaphoreHandle_t g_uart_mutex, g_tx_mutex, g_peer_mutex;
static int g_sock = -1, g_txsock = -1;

// Configured peer hostnames/IPs for hybrid discovery (empty or containing "*" enables broadcast discovery on VLAN)
constexpr int MAX_CFG_PEERS = 8;
struct CfgPeer {
  char host[48];
  sockaddr_in addr;
  bool resolved;
  uint32_t resolved_at;
};
static CfgPeer g_cfg_peers[MAX_CFG_PEERS];
static int g_cfg_peer_n = 0;
static bool g_bcast_disc = true;

// Symmetric multi-peer table (keyed by 6-byte Wi-Fi MAC node_id)
struct Peer {
  bool used = false;
  bool confirmed = false;
  uint8_t node_id[6] = {};
  uint64_t boot_id = 0;
  uint32_t rx_max_ctr = 0;
  uint64_t rx_bitmap = 0;
  int32_t last_frame_seq = -1;
  sockaddr_in addr = {};
  uint16_t short_addr = 0xFFFF;
  uint8_t flags = 0;  // zl::PF_HOUSE
  uint32_t last_seen_ms = 0;
  std::atomic<int32_t> ackseen[32];
};
static Peer g_peers[zl::MAX_PEERS];
static uint32_t g_last_chal_ms = 0;

// Broadcast echo suppression ring: remember which peer(s) delivered (nwk_src, nwk_seq) recently
struct BcastSeen {
  uint16_t src;
  uint8_t seq;
  uint8_t peer_mask;
  uint32_t ts_ms;
};
static BcastSeen g_bcast_seen[16];
static int g_bcast_pos = 0;

// requests from buttons and switches, taken by the supervisor
static std::atomic<bool> q_reflash{false}, q_provision{false}, q_reset{false};
static std::atomic<bool> g_hold{false}, g_autoflash{true}, g_auto_provision{false}, g_auto_enable{false};
static std::atomic<uint8_t> g_default_split{0}, g_default_prefer_rssi{0};
static std::atomic<bool> g_default_drop_peer{false};
static std::atomic<int> q_linktest{0};  // seconds

struct TxItem {
  uint16_t seq;  // Z's sequence number, echoed in TX_DONE
  uint8_t len, flags;
  uint8_t psdu[127];
};

// ---- serial link ----------------------------------------------------------------------------------------------------
static void link_send(uint8_t type, uint16_t seq, const void *payload, size_t len) {
  if (zwf::rom_owns_uart || g_uart_mutex == nullptr) return;  // nullptr: not started yet
  static uint8_t buf[zl::MAX_WIRE];
  xSemaphoreTake(g_uart_mutex, portMAX_DELAY);
  size_t n = zl::encode(type, seq, payload, len, buf);
  if (n) {
    uart_write_bytes(zwf::UART, buf, n);
    g_tx_bytes += n;
  }
  xSemaphoreGive(g_uart_mutex);
}
static void ctrl(uint8_t op, uint8_t arg = 0) {
  uint8_t p[2] = {op, arg};
  link_send(zl::CTRL, 0, p, 2);
}

static bool hello_fresh() { return g_hello_at != 0 && now_ms() - g_hello_at < Z_DEAD_MS; }
static bool forwarding() { return g_key_ok && g_run && hello_fresh() && (g_hello.flags & zl::F_ENABLE); }
static bool heartbeat() { return g_edge_at != 0 && now_ms() - g_edge_at < 3000; }

static bool peer_live(const Peer &p, uint32_t now) {
  return p.used && p.confirmed && (now - p.last_seen_ms) < LINK_TIMEOUT_MS;
}

static int live_peer_count() {
  if (g_peer_mutex == nullptr) return 0;
  uint32_t now = now_ms();
  int c = 0;
  xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
  for (int i = 0; i < zl::MAX_PEERS; i++)
    if (peer_live(g_peers[i], now)) c++;
  xSemaphoreGive(g_peer_mutex);
  return c;
}
static bool peer_up() { return live_peer_count() > 0; }

static uint16_t first_peer_short() {
  if (g_peer_mutex == nullptr) return 0xFFFF;
  uint32_t now = now_ms();
  uint16_t s = 0xFFFF;
  xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
  for (int i = 0; i < zl::MAX_PEERS; i++) {
    if (peer_live(g_peers[i], now) && g_peers[i].short_addr < 0xFFF8) {
      s = g_peers[i].short_addr;
      break;
    }
  }
  xSemaphoreGive(g_peer_mutex);
  return s;
}

// serial link test: PING with a time stamp, 500 per second
static std::atomic<uint32_t> g_lt_sent{0}, g_lt_recv{0}, g_lt_on{0};
static uint32_t g_lt_hist[41];  // round trip in ms, last bucket = 40 ms and more
static uint32_t g_lt_crc_w0, g_lt_crc_z0;
static char g_lt_result[200] = "not run";
static std::atomic<uint32_t> g_rtt_ms{0};  // of the 1 Hz ping

static void on_frame() {
  const uint8_t *p = g_dec.payload();
  uint16_t len = g_dec.len;
  switch (g_dec.type) {
    case zl::HELLO:
      if (len >= sizeof(zl::Hello)) {
        memcpy(&g_hello, p, sizeof(zl::Hello));
        g_hello_at = now_ms();
      }
      break;
    case zl::STATS:
      if (len > zl::N_STATS * 4 + 1) {
        for (int i = 0; i < zl::N_STATS; i++) {
          uint32_t v;
          memcpy(&v, p + 4 * i, 4);
          g_zstat[i] = v;
        }
        const char *s = (const char *) p + zl::N_STATS * 4;
        size_t rest = len - zl::N_STATS * 4;
        size_t a = strnlen(s, rest);
        snprintf(g_kids, sizeof(g_kids), "%.*s", (int) a, s);
        if (a + 1 < rest) snprintf(g_hear, sizeof(g_hear), "%.*s", (int) strnlen(s + a + 1, rest - a - 1), s + a + 1);
      }
      break;
    case zl::WIRE_OUT:
      if (len > 1 && len <= 128) {
        TxItem it;
        it.seq = g_dec.seq;
        it.flags = p[0];
        it.len = len - 1;
        memcpy(it.psdu, p + 1, it.len);
        if (!forwarding() || xQueueSend(g_txq, &it, 0) != pdTRUE) {
          g_stat[35]++;  // a frame from Z that W did not take (not forwarding, or 8 already queued)
          if (!(it.flags & zl::O_BCAST)) {
            uint8_t r = 1;
            link_send(zl::TX_DONE, it.seq, &r, 1);
          }
        }
      }
      break;
    case zl::PONG:
      if (len >= 5) {
        uint32_t t0;
        memcpy(&t0, p, 4);
        uint32_t rtt = now_ms() - t0;
        if (p[4] == 1) {  // part of a link test
          g_lt_recv++;
          g_lt_hist[rtt < 40 ? rtt : 40]++;
        } else {
          g_rtt_ms = rtt;
        }
      }
      break;
  }
}

static void data_task(void *) {
  static uint8_t buf[512];
  for (;;) {
    if (zwf::rom_owns_uart) {
      vTaskDelay(pdMS_TO_TICKS(10));
      continue;
    }
    int got = uart_read_bytes(zwf::UART, buf, 1, pdMS_TO_TICKS(20));
    if (got != 1) continue;
    size_t more = 0;
    if (uart_get_buffered_data_len(zwf::UART, &more) == ESP_OK && more)
      got += uart_read_bytes(zwf::UART, buf + 1, more < sizeof(buf) - 1 ? more : sizeof(buf) - 1, 0);
    g_rx_bytes += got;
    for (int i = 0; i < got; i++)
      if (g_dec.feed(buf[i])) on_frame();
  }
}

static void ping(uint8_t kind, size_t len) {
  static uint16_t seq = 0;
  uint8_t p[100] = {0};
  uint32_t t = now_ms();
  memcpy(p, &t, 4);
  p[4] = kind;
  for (size_t i = 5; i < len; i++) p[i] = (uint8_t) i;
  link_send(zl::PING, seq++, p, len);
}

static void link_test(int seconds) {
  snprintf(g_lt_result, sizeof(g_lt_result), "running %d s", seconds);
  ESP_LOGI(TAG, "link test: %d s at 500 packets/s", seconds);
  g_lt_sent = 0;
  g_lt_recv = 0;
  memset(g_lt_hist, 0, sizeof(g_lt_hist));
  g_lt_crc_w0 = g_dec.errors;
  g_lt_crc_z0 = g_hello.crc_errors;
  g_lt_on = 1;
  TickType_t next = xTaskGetTickCount();
  uint32_t total = (uint32_t) seconds * 500;
  for (uint32_t i = 0; i < total; i++) {
    ping(1, 100);
    g_lt_sent++;
    vTaskDelayUntil(&next, pdMS_TO_TICKS(2));
  }
  vTaskDelay(pdMS_TO_TICKS(6000));  // the last answers, and Z's next HELLO with its error count
  uint32_t recv = g_lt_recv, acc = 0;
  int p95 = -1, max = 0;
  for (int i = 0; i <= 40; i++) {
    acc += g_lt_hist[i];
    if (g_lt_hist[i]) max = i;
    if (p95 < 0 && recv && acc * 100ULL >= recv * 95ULL) p95 = i;
  }
  snprintf(g_lt_result, sizeof(g_lt_result), "%u/%u p95=%dms max=%s%dms crc_w=%u crc_z=%u",
           (unsigned) recv, (unsigned) g_lt_sent.load(), p95, max == 40 ? ">=" : "", max,
           (unsigned) (g_dec.errors - g_lt_crc_w0), (unsigned) (g_hello.crc_errors - g_lt_crc_z0));
  ESP_LOGI(TAG, "link test done: %s", g_lt_result);
  g_lt_on = 0;
}
static void linktest_task(void *) {
  for (;;) {
    int s = q_linktest.exchange(0);
    if (s > 0 && g_run) link_test(s);
    vTaskDelay(pdMS_TO_TICKS(200));
  }
}

// ---- UDP symmetric mesh with AES-128-GCM + boot-nonce replay protection ---------------------------------------------
static int hex_nibble(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

static bool parse_key(const char *hex, uint8_t out[16]) {
  if (hex == nullptr || strlen(hex) != 32) return false;
  uint8_t nonzero = 0;
  for (int i = 0; i < 16; i++) {
    int hi = hex_nibble(hex[2 * i]), lo = hex_nibble(hex[2 * i + 1]);
    if (hi < 0 || lo < 0) return false;
    out[i] = (uint8_t) ((hi << 4) | lo);
    nonzero |= out[i];
  }
  return nonzero != 0;
}

static void roll_boot_id() {
  uint64_t b = 0;
  esp_fill_random(&b, sizeof(b));
  if (b == 0) b = 1;
  g_my_boot = b;
  g_tx_ctr = 1;
}
static uint64_t get_my_boot() {
  xSemaphoreTake(g_tx_mutex, portMAX_DELAY);
  uint64_t b = g_my_boot;
  xSemaphoreGive(g_tx_mutex);
  return b;
}

static void send_raw(int sock, const sockaddr_in &to, const uint8_t *buf, size_t n) {
  for (int tries = 0; tries < 8; tries++) {
    if (sendto(sock, buf, n, 0, (const sockaddr *) &to, sizeof(to)) >= 0) return;
    g_stat[40]++;
    g_stat[41] = errno;
    vTaskDelay(pdMS_TO_TICKS(2));
  }
  g_stat[42]++;
}

// Encrypts once with a fresh monotonic tx_ctr and sends the identical authenticated datagram to all `n_addrs` targets.
static void send_pkt_multi(int sock, const sockaddr_in *addrs, int n_addrs, uint8_t type, const uint8_t *plain, size_t len) {
  if (!g_key_ok || n_addrs <= 0 || len > 140) return;
  uint8_t out[HDR_LEN + 140 + TAG_LEN];
  xSemaphoreTake(g_tx_mutex, portMAX_DELAY);
  if (g_tx_ctr == 0xFFFFFFFFU) roll_boot_id();  // never wrap nonce
  uint32_t ctr = g_tx_ctr++;
  uint64_t boot = g_my_boot;
  out[0] = PROTO_VER;
  out[1] = type;
  memcpy(out + 2, g_my_node, 6);
  memcpy(out + 8, &boot, 8);
  memcpy(out + 16, &ctr, 4);
  size_t out_len = 0;
  psa_status_t st = psa_aead_encrypt(g_key_id, PSA_ALG_GCM, out + 8, 12, out, HDR_LEN,
                                     plain, len, out + HDR_LEN, len + TAG_LEN, &out_len);
  xSemaphoreGive(g_tx_mutex);
  if (st != PSA_SUCCESS || out_len != len + TAG_LEN) return;
  size_t total = HDR_LEN + len + TAG_LEN;
  for (int i = 0; i < n_addrs; i++) send_raw(sock, addrs[i], out, total);
}

static void send_pkt(int sock, const sockaddr_in &to, uint8_t type, const uint8_t *plain, size_t len) {
  send_pkt_multi(sock, &to, 1, type, plain, len);
}

static uint8_t my_hello_flags(bool need_reply) {
  bool on_house = !(hello_fresh() && (g_hello.flags & zl::F_SPLIT));
  return (on_house ? zl::PF_HOUSE : 0) | (need_reply ? HF_NEED_REPLY : 0);
}

static void send_hello_to(int sock, const sockaddr_in &to, uint64_t echo_boot, const uint8_t dst_node[6], bool need_reply) {
  uint8_t p[19] = {};
  uint16_t s = g_hello.short_addr;
  p[0] = s & 0xff;
  p[1] = s >> 8;
  p[2] = my_hello_flags(need_reply);
  memcpy(p + 3, &echo_boot, 8);
  if (dst_node != nullptr) memcpy(p + 11, dst_node, 6);
  send_pkt(sock, to, T_HELLO, p, sizeof(p));
}

// Extract (nwk_src, nwk_seq) from an 802.15.4 MAC data frame for broadcast echo suppression.
static bool parse_nwk_key(const uint8_t *psdu, uint8_t len, uint16_t &nsrc, uint8_t &nseq) {
  if (len < 13 || (psdu[0] & 7) != 1) return false;
  uint16_t fcf = psdu[0] | (psdu[1] << 8);
  uint8_t dm = (fcf >> 10) & 3, sm = (fcf >> 14) & 3;
  uint8_t i = 3;
  if (dm == 2) i += 4;
  else if (dm == 3) i += 10;
  if (sm != 0) {
    if (!(fcf & 0x40)) i += 2;
    i += (sm == 2) ? 2 : (sm == 3 ? 8 : 0);
  }
  if (len < i + 8) return false;
  const uint8_t *n = psdu + i;
  if ((n[0] & 3) > 1) return false;
  nsrc = n[4] | (n[5] << 8);
  nseq = n[7];
  return true;
}

static void bcast_note_rx(const uint8_t *psdu, uint8_t len, int peer_idx, uint32_t now) {
  uint16_t src;
  uint8_t seq;
  if (peer_idx < 0 || peer_idx >= zl::MAX_PEERS || !parse_nwk_key(psdu, len, src, seq)) return;
  for (int i = 0; i < 16; i++) {
    if (g_bcast_seen[i].src == src && g_bcast_seen[i].seq == seq && (now - g_bcast_seen[i].ts_ms) < 2000) {
      g_bcast_seen[i].peer_mask |= (uint8_t) (1u << peer_idx);
      return;
    }
  }
  BcastSeen &e = g_bcast_seen[g_bcast_pos++ & 15];
  e.src = src;
  e.seq = seq;
  e.peer_mask = (uint8_t) (1u << peer_idx);
  e.ts_ms = now;
}

static uint8_t bcast_skip_mask(const uint8_t *psdu, uint8_t len, uint32_t now) {
  uint16_t src;
  uint8_t seq;
  if (!parse_nwk_key(psdu, len, src, seq)) return 0;
  for (int i = 0; i < 16; i++)
    if (g_bcast_seen[i].src == src && g_bcast_seen[i].seq == seq && (now - g_bcast_seen[i].ts_ms) < 2000)
      return g_bcast_seen[i].peer_mask;
  return 0;
}

// 64-packet sliding anti-replay window. Called ONLY after AES-GCM authentication succeeds.
static bool replay_accept(Peer &p, uint32_t ctr) {
  if (ctr == 0) return false;
  if (p.rx_bitmap == 0) {
    p.rx_max_ctr = ctr;
    p.rx_bitmap = 1ULL;
    return true;
  }
  if (ctr > p.rx_max_ctr) {
    uint32_t diff = ctr - p.rx_max_ctr;
    p.rx_bitmap = (diff >= 64) ? 1ULL : ((p.rx_bitmap << diff) | 1ULL);
    p.rx_max_ctr = ctr;
    return true;
  }
  uint32_t age = p.rx_max_ctr - ctr;
  if (age >= 64 || (p.rx_bitmap & (1ULL << age))) return false;
  p.rx_bitmap |= (1ULL << age);
  return true;
}

// Caller holds g_peer_mutex.
static int find_peer_by_node_locked(const uint8_t node[6]) {
  for (int i = 0; i < zl::MAX_PEERS; i++)
    if (g_peers[i].used && memcmp(g_peers[i].node_id, node, 6) == 0) return i;
  return -1;
}

static int alloc_peer_slot_locked(const uint8_t node[6], uint32_t now) {
  int i = find_peer_by_node_locked(node);
  if (i >= 0) return i;
  for (int k = 0; k < zl::MAX_PEERS; k++)
    if (!g_peers[k].used) return k;
  for (int k = 0; k < zl::MAX_PEERS; k++)
    if (!peer_live(g_peers[k], now)) return k;
  return -1;
}

static uint32_t g_probe_t[1024];
static uint16_t g_probe_rtt[1000];
static std::atomic<uint32_t> g_probe_n{0};

static void handle(const uint8_t *b, size_t n, const sockaddr_in &from) {
  if (!g_key_ok || n < HDR_LEN + TAG_LEN || n > HDR_LEN + 140 + TAG_LEN) {
    g_stat[7]++;
    return;
  }
  if (b[0] != PROTO_VER) {
    g_stat[7]++;
    return;
  }
  uint8_t type = b[1];
  const uint8_t *sender_node = b + 2;
  if (memcmp(sender_node, g_my_node, 6) == 0) return;  // own broadcast loopback
  uint64_t sender_boot;
  uint32_t ctr;
  memcpy(&sender_boot, b + 8, 8);
  memcpy(&ctr, b + 16, 4);
  if (sender_boot == 0 || ctr == 0) {
    g_stat[7]++;
    return;
  }

  size_t plen = n - HDR_LEN - TAG_LEN;
  uint8_t plain[140];
  size_t plain_len = 0;
  psa_status_t st = psa_aead_decrypt(g_key_id, PSA_ALG_GCM, b + 8, 12, b, HDR_LEN,
                                     b + HDR_LEN, plen + TAG_LEN, plain, sizeof(plain), &plain_len);
  if (st != PSA_SUCCESS || plain_len != plen) {
    g_stat[7]++;
    return;
  }

  sockaddr_in rp = from;
  rp.sin_port = htons(PORT);
  uint32_t now = now_ms();

  if (type == T_HELLO && plen >= 17) {
    uint16_t pshort = plain[0] | (plain[1] << 8);
    uint8_t pflags = plain[2];
    uint64_t echo_boot;
    memcpy(&echo_boot, plain + 3, 8);
    const uint8_t *dst_node = plain + 11;
    bool dst_is_me = memcmp(dst_node, g_my_node, 6) == 0;
    static const uint8_t ZERO6[6] = {};
    bool dst_is_zero = memcmp(dst_node, ZERO6, 6) == 0;

    if (dst_is_me && echo_boot == get_my_boot()) {
      bool send_confirm = false;
      xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
      int pi = alloc_peer_slot_locked(sender_node, now);
      if (pi >= 0) {
        Peer &p = g_peers[pi];
        bool same_session = p.used && p.confirmed && memcmp(p.node_id, sender_node, 6) == 0 && p.boot_id == sender_boot;
        if (same_session) {
          if (!replay_accept(p, ctr)) {
            g_stat[39]++;
            xSemaphoreGive(g_peer_mutex);
            return;
          }
        } else {
          p.used = true;
          p.confirmed = true;
          memcpy(p.node_id, sender_node, 6);
          p.boot_id = sender_boot;
          p.rx_max_ctr = ctr;
          p.rx_bitmap = 1ULL;
          p.last_frame_seq = -1;
          for (int k = 0; k < 32; k++) p.ackseen[k] = -1;
        }
        p.addr = rp;
        p.short_addr = pshort;
        p.flags = pflags & zl::PF_HOUSE;
        p.last_seen_ms = now;
        g_stat[6]++;
        send_confirm = (pflags & HF_NEED_REPLY) != 0;
      }
      xSemaphoreGive(g_peer_mutex);
      if (send_confirm && forwarding()) send_hello_to(g_sock, rp, sender_boot, sender_node, false);
    } else if (forwarding() && (dst_is_zero || dst_is_me)) {
      // Unconfirmed discovery or stale boot: do NOT touch peers[]; reply with a rate-limited challenge echoing sender_boot.
      if (now - g_last_chal_ms >= 200) {
        g_last_chal_ms = now;
        send_hello_to(g_sock, rp, sender_boot, sender_node, true);
      }
    }
    return;
  }

  // Every non-HELLO packet requires a confirmed peer session with matching boot_id and fresh replay counter.
  int pi = -1;
  bool frame_dup = false;
  sockaddr_in peer_addr = rp;
  xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
  pi = find_peer_by_node_locked(sender_node);
  if (pi < 0 || !g_peers[pi].confirmed || g_peers[pi].boot_id != sender_boot || !replay_accept(g_peers[pi], ctr)) {
    g_stat[39]++;
    xSemaphoreGive(g_peer_mutex);
    return;
  }
  Peer &p = g_peers[pi];
  p.last_seen_ms = now;
  peer_addr = p.addr;
  if (type == T_ACK && plen >= 2) {
    uint16_t aseq = plain[0] | (plain[1] << 8);
    p.ackseen[aseq & 31] = aseq;
    g_stat[2]++;
    xSemaphoreGive(g_peer_mutex);
    return;
  }
  if (type == T_FRAME && plen >= 4) {
    uint16_t seq = plain[0] | (plain[1] << 8);
    uint8_t fflags = plain[2];
    uint8_t len = plain[3];
    if (len > 127 || plen < (size_t) 4 + len) {
      xSemaphoreGive(g_peer_mutex);
      return;
    }
    bool is_bcast = (fflags & F_BCAST_FRAME) != 0;
    if (!is_bcast) {
      if ((int32_t) seq == p.last_frame_seq) frame_dup = true;
      else p.last_frame_seq = seq;
    } else {
      bcast_note_rx(plain + 4, len, pi, now);
    }
    xSemaphoreGive(g_peer_mutex);

    if (!forwarding()) return;  // stay silent so the sender times out and routes elsewhere
    g_stat[36]++;
    if (!is_bcast) {
      uint8_t a[2] = {(uint8_t) (seq & 0xff), (uint8_t) (seq >> 8)};
      send_pkt(g_sock, peer_addr, T_ACK, a, 2);
      g_stat[37]++;
    }
    if (frame_dup) return;
    g_stat[1]++;
    uint8_t out[1 + 127];
    out[0] = (uint8_t) g_lqi;
    memcpy(out + 1, plain + 4, len);
    link_send(zl::WIRE_IN, seq, out, 1 + len);
    return;
  }
  xSemaphoreGive(g_peer_mutex);

  if (type == T_PROBE && plen >= 2) {
    send_pkt(g_sock, peer_addr, T_PROBER, plain, 2);
  } else if (type == T_PROBER && plen >= 2) {
    uint16_t seq = plain[0] | (plain[1] << 8);
    uint32_t rtt = now_ms() - g_probe_t[seq & 1023];
    static const uint32_t edge[7] = {5, 10, 20, 40, 80, 160, 320};
    int i = 0;
    while (i < 7 && rtt >= edge[i]) i++;
    if (i < 7) g_stat[28 + i]++;
    g_stat[27]++;
    uint32_t k = g_probe_n++;
    if (k < 1000) g_probe_rtt[k] = rtt > 65535 ? 65535 : rtt;
  }
}

static void rx_task(void *) {
  uint8_t buf[220];
  for (;;) {
    sockaddr_in from;
    socklen_t fl = sizeof(from);
    int n = recvfrom(g_sock, buf, sizeof(buf), 0, (sockaddr *) &from, &fl);
    if (n > 0) handle(buf, (size_t) n, from);
    else vTaskDelay(pdMS_TO_TICKS(10));
  }
}

static void hist(uint32_t ms) {
  static const uint32_t edge[7] = {5, 10, 20, 40, 80, 160, 320};
  int i = 0;
  while (i < 7 && ms >= edge[i]) i++;
  g_stat[16 + i]++;
}
static void tx_done(const TxItem &it, bool ok) {
  uint8_t r = ok ? 0 : 1;
  link_send(zl::TX_DONE, it.seq, &r, 1);
}

// Stop and wait for unicast (120 ms, 60 ms, 60 ms + 300 ms late); broadcast fans out once with echo suppression.
static void send_frame(const TxItem &it, bool bcast) {
  static uint16_t next = 1;
  uint16_t seq = next++;
  uint8_t p[4 + 127];
  p[0] = seq & 0xff;
  p[1] = seq >> 8;
  p[2] = bcast ? F_BCAST_FRAME : 0;
  p[3] = it.len;
  memcpy(p + 4, it.psdu, it.len);
  uint32_t now = now_ms();

  if (bcast) {
    sockaddr_in addrs[zl::MAX_PEERS];
    int n_addrs = 0;
    xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
    uint8_t skip = bcast_skip_mask(it.psdu, it.len, now);
    for (int i = 0; i < zl::MAX_PEERS; i++)
      if (peer_live(g_peers[i], now) && !(skip & (1u << i))) addrs[n_addrs++] = g_peers[i].addr;
    xSemaphoreGive(g_peer_mutex);
    if (n_addrs > 0) {
      send_pkt_multi(g_txsock, addrs, n_addrs, T_FRAME, p, 4 + it.len);
      g_stat[0] += n_addrs;
    }
    return;
  }

  // Unicast: route by 802.15.4 MAC destination short address (psdu[5..6]) -> matching live peer IP.
  if (it.len < 7) {
    tx_done(it, false);
    return;
  }
  uint16_t dst_short = it.psdu[5] | (it.psdu[6] << 8);
  int pi = -1;
  sockaddr_in dst_addr = {};
  xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
  for (int i = 0; i < zl::MAX_PEERS; i++) {
    if (peer_live(g_peers[i], now) && g_peers[i].short_addr == dst_short) {
      pi = i;
      dst_addr = g_peers[i].addr;
      break;
    }
  }
  xSemaphoreGive(g_peer_mutex);
  if (pi < 0) {
    g_stat[35]++;
    tx_done(it, false);
    return;
  }

  g_peers[pi].ackseen[seq & 31] = -1;
  static const uint32_t wait_for[3] = {120, 60, 60};
  uint32_t first = now_ms();
  for (int attempt = 0; attempt < 3; attempt++) {
    send_pkt(g_txsock, dst_addr, T_FRAME, p, 4 + it.len);  // each retry gets a new tx_ctr + GCM tag
    g_stat[0]++;
    if (attempt == 0) g_stat[38]++;
    uint32_t t0 = now_ms();
    while (now_ms() - t0 < wait_for[attempt]) {
      vTaskDelay(1);
      if (g_peers[pi].ackseen[seq & 31] == seq) {
        hist(now_ms() - first);
        tx_done(it, true);
        return;
      }
    }
    g_stat[3]++;
  }
  uint32_t t1 = now_ms();
  while (now_ms() - t1 < 300) {
    vTaskDelay(1);
    if (g_peers[pi].ackseen[seq & 31] == seq) {
      g_stat[43]++;
      g_stat[44] = now_ms() - first;
      hist(now_ms() - first);
      tx_done(it, true);
      return;
    }
  }
  g_stat[4]++;
  hist(100000);
  tx_done(it, false);
}

static bool resolve_cfg_peer(CfgPeer &cp, uint32_t now) {
  if (cp.resolved && (now - cp.resolved_at) < 30000) return true;
  addrinfo hints = {}, *res = nullptr;
  hints.ai_family = AF_INET;
  hints.ai_socktype = SOCK_DGRAM;
  if (getaddrinfo(cp.host, nullptr, &hints, &res) == 0 && res != nullptr) {
    cp.addr = *(const sockaddr_in *) res->ai_addr;
    cp.addr.sin_port = htons(PORT);
    cp.resolved = true;
    cp.resolved_at = now;
    freeaddrinfo(res);
    return true;
  }
  if (res) freeaddrinfo(res);
  cp.resolved_at = now;
  return cp.resolved;
}

static void send_keepalives_and_discover(uint32_t now, uint32_t &last_ka, uint32_t &last_disc) {
  if (now - last_ka >= 2000) {
    last_ka = now;
    struct KaTarget { sockaddr_in addr; uint64_t boot; uint8_t node[6]; };
    KaTarget targets[zl::MAX_PEERS];
    int nt = 0;
    xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
    for (int i = 0; i < zl::MAX_PEERS; i++) {
      if (peer_live(g_peers[i], now)) {
        targets[nt].addr = g_peers[i].addr;
        targets[nt].boot = g_peers[i].boot_id;
        memcpy(targets[nt].node, g_peers[i].node_id, 6);
        nt++;
      }
    }
    xSemaphoreGive(g_peer_mutex);
    for (int i = 0; i < nt; i++) send_hello_to(g_txsock, targets[i].addr, targets[i].boot, targets[i].node, false);
  }
  if (now - last_disc >= 3000) {
    last_disc = now;
    if (g_bcast_disc) {
      sockaddr_in bcast = {};
      bcast.sin_family = AF_INET;
      bcast.sin_port = htons(PORT);
      bcast.sin_addr.s_addr = htonl(INADDR_BROADCAST);
      send_hello_to(g_txsock, bcast, 0, nullptr, true);
    }
    for (int k = 0; k < g_cfg_peer_n; k++) {
      if (!resolve_cfg_peer(g_cfg_peers[k], now)) continue;
      bool already_live = false;
      xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
      for (int i = 0; i < zl::MAX_PEERS; i++) {
        if (peer_live(g_peers[i], now) && g_peers[i].addr.sin_addr.s_addr == g_cfg_peers[k].addr.sin_addr.s_addr) {
          already_live = true;
          break;
        }
      }
      xSemaphoreGive(g_peer_mutex);
      if (!already_live) send_hello_to(g_txsock, g_cfg_peers[k].addr, 0, nullptr, true);
    }
  }
}

static void tx_task(void *) {
  uint32_t last_ka = 0, last_disc = 0;
  for (;;) {
    if (forwarding()) send_keepalives_and_discover(now_ms(), last_ka, last_disc);
    TxItem it;
    if (xQueueReceive(g_txq, &it, pdMS_TO_TICKS(20)) != pdTRUE) continue;
    bool bcast = it.flags & zl::O_BCAST;
    if (peer_up()) {
      send_frame(it, bcast);
    } else if (!bcast) {
      g_stat[35]++;
      tx_done(it, false);
    }
  }
}

static void probe_task(void *) {  // 1000 authenticated echo probes to the first live peer, 25 ms apart
  for (int i = 26; i < 35; i++) g_stat[i] = 0;
  g_probe_n = 0;
  sockaddr_in target = {};
  bool have = false;
  uint32_t now = now_ms();
  xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
  for (int i = 0; i < zl::MAX_PEERS; i++) {
    if (peer_live(g_peers[i], now)) {
      target = g_peers[i].addr;
      have = true;
      break;
    }
  }
  xSemaphoreGive(g_peer_mutex);
  for (uint16_t seq = 0; seq < 1000 && have && g_key_ok; seq++) {
    uint8_t p[2] = {(uint8_t) (seq & 0xff), (uint8_t) (seq >> 8)};
    g_probe_t[seq & 1023] = now_ms();
    send_pkt(g_txsock, target, T_PROBE, p, 2);
    g_stat[26]++;
    vTaskDelay(pdMS_TO_TICKS(25));
  }
  vTaskDelete(nullptr);
}

static std::string probe_line() {
  uint32_t n = g_probe_n;
  if (n > 1000) n = 1000;
  int p95 = -1;
  if (n) {
    static uint16_t tmp[1000];
    memcpy(tmp, g_probe_rtt, n * 2);
    std::sort(tmp, tmp + n);
    p95 = tmp[(n * 95 - 1) / 100];
  }
  char b[255];
  snprintf(b, sizeof(b), "sent=%u answered=%u p95=%dms rtt<5/10/20/40/80/160/320 %u/%u/%u/%u/%u/%u/%u | dgram_rx=%u sendto_fail=%u gaveup=%u late=%u lastlate=%ums",
           (unsigned) g_stat[26], (unsigned) g_stat[27], p95, (unsigned) g_stat[28], (unsigned) g_stat[29],
           (unsigned) g_stat[30], (unsigned) g_stat[31], (unsigned) g_stat[32], (unsigned) g_stat[33],
           (unsigned) g_stat[34], (unsigned) g_stat[36], (unsigned) g_stat[40], (unsigned) g_stat[42],
           (unsigned) g_stat[43], (unsigned) g_stat[44]);
  return b;
}

// ---- Z's console (diagnostic UART) ----------------------------------------------------------------------------------
static char g_ring[16384];
static size_t g_ring_n = 0;  // total bytes ever written
static SemaphoreHandle_t g_diag_mutex;

static void diag_task(void *) {
  static char line[240];
  size_t n = 0;
  for (;;) {
    uint8_t b;
    if (uart_read_bytes(DIAG, &b, 1, portMAX_DELAY) != 1) continue;
    if (b == '\n') {
      line[n] = 0;
      if (n) {
        ESP_LOGI("Z", "%s", line);
        snprintf(g_lastlog, sizeof(g_lastlog), "%s", line);
        for (size_t i = 0; i <= n; i++) g_ring[g_ring_n++ % sizeof(g_ring)] = i == n ? '\n' : line[i];
      }
      n = 0;
    } else if (b >= 32 && b < 127 && n < sizeof(line) - 1) {
      line[n++] = (char) b;
    }
  }
}
static void shell(const char *cmd) {
  if (strncmp(cmd, "split ", 6) == 0) ctrl(zl::OP_SPLIT, (uint8_t) atoi(cmd + 6));
  if (strncmp(cmd, "prefer ", 7) == 0) {
    int v = atoi(cmd + 7);
    ctrl(zl::OP_PREFER_RSSI, (uint8_t) (v < 0 ? -v : v));
  }
  if (strcmp(cmd, "drop on") == 0) ctrl(zl::OP_DROP_PEER, 1);
  if (strcmp(cmd, "drop off") == 0) ctrl(zl::OP_DROP_PEER, 0);
  if (g_diag_mutex == nullptr) return;
  xSemaphoreTake(g_diag_mutex, portMAX_DELAY);
  uart_write_bytes(DIAG, "\n", 1);
  uart_write_bytes(DIAG, cmd, strlen(cmd));
  uart_write_bytes(DIAG, "\n", 1);
  xSemaphoreGive(g_diag_mutex);
}
static void arm(bool on) {
  ctrl(zl::OP_ARM, on);
  shell(on ? "arm on" : "arm off");  // the console route works with the data link down
}
static void dump_task(void *) {  // replays the kept Z log into W's log, slowly enough for the API
  size_t end = g_ring_n, start = end > sizeof(g_ring) ? end - sizeof(g_ring) : 0;
  std::string l;
  ESP_LOGI(TAG, "Z log dump: %u bytes kept", (unsigned) (end - start));
  for (size_t i = start; i < end; i++) {
    char c = g_ring[i % sizeof(g_ring)];
    if (c != '\n') {
      l.push_back(c);
      continue;
    }
    ESP_LOGI("Zlog", "%s", l.c_str());
    l.clear();
    vTaskDelay(pdMS_TO_TICKS(20));
  }
  ESP_LOGI(TAG, "Z log dump end");
  vTaskDelete(nullptr);
}
static void dump_log() { xTaskCreate(dump_task, "zdump", 4096, nullptr, 2, nullptr); }

// ---- supervisor ------------------------------------------------------------------------------------------------------
static void set_d1(bool on) { gpio_set_level(PIN_D1, on); }

// Forwarding on: Z is told to start with all switches off (kill-switch rule), then D1 goes high.
// auto_enable and default_split apply once on W's first boot into RUN, never overriding a manual Wire OFF
// across a later Z reset or reflash.
static bool g_boot_defaults_applied = false;
static void enter_run(const char *why) {
  ctrl(zl::OP_ALL_OFF);
  vTaskDelay(pdMS_TO_TICKS(20));
  set_d1(true);
  g_run = true;
  if (!g_boot_defaults_applied) {
    g_boot_defaults_applied = true;
    uint8_t sp = g_default_split.load();
    if (sp >= 11 && sp <= 26) ctrl(zl::OP_SPLIT, sp);
    uint8_t pr = g_default_prefer_rssi.load();
    if (pr >= 30 && pr <= 100) ctrl(zl::OP_PREFER_RSSI, pr);
    if (g_default_drop_peer) ctrl(zl::OP_DROP_PEER, 1);
    if (g_auto_enable) ctrl(zl::OP_ENABLE, 1);
  }
  zwf::say(why);
}
static void leave_run() {
  g_run = false;
  set_d1(false);
}
static bool app_matches() { return memcmp(g_hello.app_id, Z_APP_ID, 16) == 0; }

// Asks for a HELLO up to `ms`. Returns true when one arrived (of any version).
static bool wait_hello(uint32_t ms) {
  uint32_t t0 = now_ms();
  g_hello_at = 0;
  uint32_t asked = 0;
  while (now_ms() - t0 < ms) {
    if (g_hello_at != 0) return true;
    if (now_ms() - asked > 3000) {
      link_send(zl::HELLO_REQ, 0, nullptr, 0);
      asked = now_ms();
    }
    vTaskDelay(pdMS_TO_TICKS(20));
  }
  return false;
}

static int g_sync_retries = 0;
static uint32_t g_retry_at = 0;

static void fail(const char *why) {
  char s[96];
  snprintf(s, sizeof(s), "FAILED: %s", why);
  zwf::say(s);
}

// The ROM part of the flow, then wait for Z to come up with our image.
static void flash_z(bool provision) {
  leave_run();
  bool same = false;
  zwf::progress = 0;
  zwf::rom_owns_uart = true;
  vTaskDelay(pdMS_TO_TICKS(50));
  uart_set_baudrate(zwf::UART, 115200);
  const char *err = zwf::rom_update(provision, same);
  if (!provision && err != nullptr && g_auto_provision && strstr(err, "another layout") != nullptr) {
    ESP_LOGW(TAG, "Z has a foreign/blank partition layout and auto_provision is on: provisioning Z");
    zwf::say("auto-provisioning Z");
    zwf::progress = 0;
    err = zwf::rom_update(true, same);
  }
  zwf::reset_run();  // every exit from the ROM releases BOOT and pulses RESET
  uart_wait_tx_done(zwf::UART, pdMS_TO_TICKS(100));
  uart_set_baudrate(zwf::UART, zl::DATA_BAUD);
  uart_flush_input(zwf::UART);
  zwf::rom_owns_uart = false;
  if (err != nullptr) {
    fail(err);
    if (strcmp(err, "no ROM sync") == 0 && g_sync_retries < 6) {
      g_sync_retries++;
      g_retry_at = now_ms() + 600000;
    }
    return;
  }
  zwf::say("waiting for Z to start");
  if (wait_hello(20000) && app_matches()) enter_run(same ? "RUN: Z has our firmware" : "RUN: Z flashed and running");
  else fail(same ? "image correct, Z does not start" : "written, but no HELLO with our id");
}

// W must not half-write Z from an image of its own that may still be rolled back.
static void wait_own_image_verified() {
  esp_ota_img_states_t st;
  for (int i = 0; i < 180; i++) {
    if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &st) != ESP_OK || st != ESP_OTA_IMG_PENDING_VERIFY) return;
    if (i == 0) zwf::say("waiting for W's own image to be confirmed");
    vTaskDelay(pdMS_TO_TICKS(1000));
  }
}

static void listen_and_decide() {
  zwf::say("listening for Z");
  bool got = wait_hello(16000);
  if (got && app_matches()) {
    enter_run("RUN: Z has our firmware");
    return;
  }
  if (!got && heartbeat()) {
    fail("Z runs, data link down");  // no reset, no retries
    return;
  }
  if (!g_autoflash) {
    zwf::say("Z outdated or silent; auto-flash is off");
    return;
  }
  wait_own_image_verified();
  flash_z(false);
}

static void send_peer_table_to_z() {
  uint8_t p[1 + zl::MAX_PEERS * sizeof(zl::PeerEntry)];
  uint8_t n = 0;
  uint32_t now = now_ms();
  xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
  for (int i = 0; i < zl::MAX_PEERS; i++) {
    if (peer_live(g_peers[i], now) && g_peers[i].short_addr < 0xFFF8) {
      zl::PeerEntry e;
      e.short_addr = g_peers[i].short_addr;
      e.flags = g_peers[i].flags;
      memcpy(p + 1 + n * sizeof(zl::PeerEntry), &e, sizeof(e));
      n++;
    }
  }
  xSemaphoreGive(g_peer_mutex);
  p[0] = n;
  link_send(zl::PEER, 0, p, 1 + n * sizeof(zl::PeerEntry));
}

static void supervisor_task(void *) {
  while (g_hold) {
    zwf::say("HELD: Z in reset");
    while (g_hold) vTaskDelay(pdMS_TO_TICKS(200));
    zwf::reset_run();
    vTaskDelay(pdMS_TO_TICKS(1000));
  }
  listen_and_decide();
  uint32_t last_peer = 0, last_ping = 0, last_rate = now_ms(), bytes = 0;
  bool held = false, was_enabled = false;
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(100));
    uint32_t now = now_ms();
    if (g_hold) {
      if (!held) {
        leave_run();
        gpio_set_level(zwf::PIN_RST, 0);
        zwf::say("HELD: Z in reset");
        held = true;
      }
      q_reflash = q_provision = q_reset = false;  // no buttons act on Z while it is held
      continue;
    }
    if (held) {
      held = false;
      zwf::reset_run();
      listen_and_decide();
    }
    if (q_provision.exchange(false)) {
      flash_z(true);
    } else if (q_reflash.exchange(false)) {
      flash_z(false);
    } else if (q_reset.exchange(false)) {
      zwf::say("resetting Z");
      leave_run();
      zwf::reset_run();
      if (wait_hello(10000) && app_matches()) enter_run("RUN: Z has our firmware");
      else fail("no HELLO after reset");
    } else if (g_retry_at && (int32_t) (now - g_retry_at) >= 0) {
      g_retry_at = 0;
      if (!heartbeat() && g_autoflash) flash_z(false);
    }
    if (g_run && !hello_fresh()) {
      leave_run();
      zwf::say(heartbeat() ? "Z silent: data link down (heartbeat present)" : "Z silent: no HELLO, no heartbeat");
    } else if (!g_run && hello_fresh() && app_matches()) {
      enter_run("RUN: Z is back");
    } else if (g_run && !app_matches()) {
      leave_run();
      listen_and_decide();
    }
    // wire counters start fresh whenever Z reports the wire newly on
    bool en = g_run && (g_hello.flags & zl::F_ENABLE);
    if (en && !was_enabled) {
      for (int i = 0; i < 48; i++)
        if (i != 6 && i != 7 && i != 39) g_stat[i] = 0;
    }
    was_enabled = en;
    if (g_run && now - last_peer >= 2000) {
      last_peer = now;
      send_peer_table_to_z();
    }
    if (g_run && !g_lt_on && now - last_ping >= 1000) {
      last_ping = now;
      ping(0, 5);
    }
    if (now - last_rate >= 5000) {
      uint32_t total = g_rx_bytes + g_tx_bytes;
      g_bps = (total - bytes) * 1000 / (now - last_rate);
      bytes = total;
      last_rate = now;
    }
  }
}

static void alive_task(void *) {  // D0 edges from Z
  int last = gpio_get_level(PIN_ALIVE);
  for (;;) {
    int v = gpio_get_level(PIN_ALIVE);
    if (v != last) {
      g_edge_at = now_ms();
      last = v;
    }
    vTaskDelay(pdMS_TO_TICKS(50));
  }
}

// ---- start -----------------------------------------------------------------------------------------------------------
static void uart_up(uart_port_t port, int tx, int rx, int baud, int rxbuf, int txbuf) {
  uart_config_t cfg = {};
  cfg.baud_rate = baud;
  cfg.data_bits = UART_DATA_8_BITS;
  cfg.parity = UART_PARITY_DISABLE;
  cfg.stop_bits = UART_STOP_BITS_1;
  cfg.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
  cfg.source_clk = UART_SCLK_DEFAULT;
  esp_err_t e = uart_driver_install(port, rxbuf, txbuf, 0, nullptr, 0);
  if (e != ESP_OK) ESP_LOGE(TAG, "uart %d: %d", (int) port, (int) e);
  uart_param_config(port, &cfg);
  uart_set_pin(port, tx, rx, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);
  gpio_set_pull_mode((gpio_num_t) rx, GPIO_PULLUP_ONLY);
}

static void parse_peers_csv(const char *csv) {
  g_cfg_peer_n = 0;
  g_bcast_disc = false;
  if (csv == nullptr || csv[0] == '\0') {
    g_bcast_disc = true;
    return;
  }
  const char *p = csv;
  while (*p) {
    while (*p == ' ' || *p == ',') p++;
    if (!*p) break;
    const char *start = p;
    while (*p && *p != ',') p++;
    const char *end = p;
    while (end > start && end[-1] == ' ') end--;
    size_t len = (size_t) (end - start);
    if (len == 1 && start[0] == '*') {
      g_bcast_disc = true;
    } else if (len > 0 && g_cfg_peer_n < MAX_CFG_PEERS) {
      CfgPeer &cp = g_cfg_peers[g_cfg_peer_n++];
      memset(&cp, 0, sizeof(cp));
      size_t n = len < sizeof(cp.host) - 1 ? len : sizeof(cp.host) - 1;
      memcpy(cp.host, start, n);
      cp.host[n] = '\0';
    }
  }
  if (g_cfg_peer_n == 0) g_bcast_disc = true;
}

static void start(const char *peers_csv, const char *key_hex, int lqi) {
  static bool started = false;
  if (started) return;
  started = true;
  parse_peers_csv(peers_csv);
  g_lqi = lqi;
  esp_read_mac(g_my_node, ESP_MAC_WIFI_STA);
  roll_boot_id();
  for (int i = 0; i < zl::MAX_PEERS; i++)
    for (int k = 0; k < 32; k++) g_peers[i].ackseen[k] = -1;

  if (key_hex == nullptr || key_hex[0] == '\0') {
    g_key_empty = true;
    ESP_LOGW(TAG, "NO KEY: link_key not set (factory mode); UDP wire disabled until adopted");
  } else if (parse_key(key_hex, g_key)) {
    psa_status_t init_st = psa_crypto_init();
    psa_key_attributes_t attr = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_usage_flags(&attr, PSA_KEY_USAGE_ENCRYPT | PSA_KEY_USAGE_DECRYPT);
    psa_set_key_algorithm(&attr, PSA_ALG_GCM);
    psa_set_key_type(&attr, PSA_KEY_TYPE_AES);
    psa_set_key_bits(&attr, 128);
    if (init_st == PSA_SUCCESS && psa_import_key(&attr, g_key, 16, &g_key_id) == PSA_SUCCESS) {
      g_key_ok = true;
    } else {
      ESP_LOGE(TAG, "psa_import_key(AES-128-GCM) failed");
    }
    psa_reset_key_attributes(&attr);
  } else {
    ESP_LOGE(TAG, "BAD KEY: zwire_link_key must be exactly 32 non-zero hex chars; UDP wire disabled");
  }

  zwf::pins_init();
  if (g_hold) gpio_set_level(zwf::PIN_RST, 0);
  gpio_set_level(PIN_D1, 0);
  gpio_set_direction(PIN_D1, GPIO_MODE_OUTPUT);
  gpio_set_direction(PIN_ALIVE, GPIO_MODE_INPUT);
  gpio_set_pull_mode(PIN_ALIVE, GPIO_PULLDOWN_ONLY);
  g_uart_mutex = xSemaphoreCreateMutex();
  g_diag_mutex = xSemaphoreCreateMutex();
  g_tx_mutex = xSemaphoreCreateMutex();
  g_peer_mutex = xSemaphoreCreateMutex();
  uart_up(zwf::UART, 17, 16, zl::DATA_BAUD, 8192, 4096);
  uart_up(DIAG, 20, 19, zl::DIAG_BAUD, 4096, 1024);
  g_txq = xQueueCreate(8, sizeof(TxItem));
  g_sock = ::socket(AF_INET, SOCK_DGRAM, IPPROTO_IP);
  g_txsock = ::socket(AF_INET, SOCK_DGRAM, IPPROTO_IP);
  int one = 1;
  setsockopt(g_sock, SOL_SOCKET, SO_BROADCAST, &one, sizeof(one));
  setsockopt(g_txsock, SOL_SOCKET, SO_BROADCAST, &one, sizeof(one));
  sockaddr_in me = {};
  me.sin_family = AF_INET;
  me.sin_port = htons(PORT);
  me.sin_addr.s_addr = htonl(INADDR_ANY);
  if (bind(g_sock, (sockaddr *) &me, sizeof(me)) != 0) ESP_LOGE(TAG, "bind failed");
  xTaskCreate(data_task, "zw_data", 6144, nullptr, 7, nullptr);
  xTaskCreate(rx_task, "zw_rx", 6144, nullptr, 6, nullptr);
  xTaskCreate(tx_task, "zw_tx", 6144, nullptr, 5, nullptr);
  xTaskCreate(diag_task, "zw_diag", 4096, nullptr, 3, nullptr);
  xTaskCreate(alive_task, "zw_alive", 2048, nullptr, 3, nullptr);
  xTaskCreate(linktest_task, "zw_ltest", 4096, nullptr, 4, nullptr);
  xTaskCreate(supervisor_task, "zw_sup", 8192, nullptr, 2, nullptr);
}

// ---- what the YAML reads ---------------------------------------------------------------------------------------------
// Counter numbers are those of the single-chip shim (zwire_shim.h); 35 = frames from Z that W did not take.
static uint32_t stat(int i) {
  if (i == 25) {
    uint8_t ch = 0;
    wifi_second_chan_t sc;
    esp_wifi_get_channel(&ch, &sc);
    return ch;
  }
  if (i == 11) return first_peer_short();
  if (i < 0 || i >= 64) return 0;
  return zl::z_owns(i) ? (uint32_t) g_zstat[i] : (uint32_t) g_stat[i];
}
static bool z_flag(uint8_t f) { return hello_fresh() && (g_hello.flags & f); }
static bool link_ok() { return forwarding() && peer_up(); }
static std::string peers_str() {
  char b[64] = "";
  int o = 0, cnt = 0;
  uint32_t now = now_ms();
  if (g_peer_mutex != nullptr) {
    xSemaphoreTake(g_peer_mutex, portMAX_DELAY);
    for (int i = 0; i < zl::MAX_PEERS; i++) {
      if (peer_live(g_peers[i], now)) {
        if (cnt > 0 && o + 1 < (int) sizeof(b)) b[o++] = ',';
        o += snprintf(b + o, sizeof(b) - o, "%04x%s", (unsigned) g_peers[i].short_addr,
                      (g_peers[i].flags & zl::PF_HOUSE) ? "" : "s");
        cnt++;
      }
    }
    xSemaphoreGive(g_peer_mutex);
  }
  char out[80];
  snprintf(out, sizeof(out), "%d(%s)", cnt, b);
  return out;
}
static std::string status_line() {
  char b[255];
  std::string ps = peers_str();
  snprintf(b, sizeof(b), "%sen=%d iso=%d deaf=%d link=%d tx=%u rx=%u ack=%u rt=%u fail=%u drop=%u ping=%u/%u ch=%u/%u | lost=%u/%u/%u/%u | gcm a=%u r=%u | rtt %u/%u/%u/%u/%u/%u/%u/%u | own=%04x peers=%s",
           g_key_ok ? "" : (g_key_empty ? "NO KEY | " : "BAD KEY | "), z_flag(zl::F_ENABLE), z_flag(zl::F_ISOLATE), z_flag(zl::F_DEAF), link_ok(),
           (unsigned) stat(0), (unsigned) stat(1), (unsigned) stat(2), (unsigned) stat(3), (unsigned) stat(4),
           (unsigned) stat(5), (unsigned) stat(8), (unsigned) stat(9), (unsigned) stat(24), (unsigned) stat(25),
           (unsigned) stat(13), (unsigned) stat(14), (unsigned) stat(15), (unsigned) stat(35),
           (unsigned) stat(7), (unsigned) stat(39),
           (unsigned) stat(16), (unsigned) stat(17), (unsigned) stat(18), (unsigned) stat(19), (unsigned) stat(20),
           (unsigned) stat(21), (unsigned) stat(22), (unsigned) stat(23), (unsigned) stat(10), ps.c_str());
  return b;
}
static std::string transit_line() {
  char b[80];
  snprintf(b, sizeof(b), "transit=%u last_src=%04x last_dst=%04x", (unsigned) stat(45), (unsigned) stat(46), (unsigned) stat(47));
  return b;
}
static std::string z_id() {
  if (g_hello_at == 0) return "";
  return std::string(g_hello.app_id, strnlen(g_hello.app_id, 16));
}
static std::string z_reset_reason() {
  if (g_hello_at == 0) return "";
  static const char *const names[] = {"unknown", "power on", "external pin", "software", "panic", "interrupt watchdog",
                                      "task watchdog", "watchdog", "deep sleep", "brownout", "SDIO", "USB", "JTAG",
                                      "efuse", "power glitch", "CPU lockup"};
  return g_hello.reset_reason < 16 ? names[g_hello.reset_reason] : "?";
}
static std::string hello_line() {
  if (g_hello_at == 0) return "none";
  char b[200];
  snprintf(b, sizeof(b), "id=%.16s up=%u boot=%u nwk=%04x ch=%u joined=%d d1=%d armed=%d crc_z=%u crc_w=%u hb=%d age=%us",
           g_hello.app_id, (unsigned) g_hello.uptime_s, (unsigned) g_hello.boots, (unsigned) g_hello.short_addr,
           (unsigned) g_hello.channel, z_flag(zl::F_JOINED), z_flag(zl::F_D1), z_flag(zl::F_ARMED),
           (unsigned) g_hello.crc_errors, (unsigned) g_dec.errors, heartbeat(), (unsigned) ((now_ms() - g_hello_at) / 1000));
  return b;
}
}  // namespace zww
