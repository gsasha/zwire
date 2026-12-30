// See shim.h. The radio logic below is the single-chip shim v19 unchanged; only the transport differs: frames for the
// other unit go to W as WIRE_OUT and W answers TX_DONE; frames from the other unit arrive as WIRE_IN.
#include <atomic>
#include <cstdio>
#include <cstring>
#include <initializer_list>
#include "driver/gpio.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_zigbee.h"
#include "ezbee/nwk.h"
#include "ezbee/platform/radio.h"
#include "ezbee/zdo.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "shim.h"
#include "zwire_link.h"

extern "C" {
ezb_err_t __real_ezb_plat_radio_transmit(ezb_radio_frame_t *frame);
ezb_err_t __real_ezb_plat_radio_receive(uint8_t channel);
void __real_ezb_plat_radio_receive_done(ezb_radio_frame_t *frame, ezb_err_t error);
void __real_ezb_plat_radio_transmit_done(ezb_radio_frame_t *frame, ezb_radio_frame_t *ack_frame, ezb_err_t error);
}

namespace {

constexpr uint32_t LINK_TIMEOUT_MS = 6000;  // no PEER from W for this long: the link is down
constexpr uint8_t D1_LOW_TICKS = 5;         // 500 ms continuous low (at 100 ms shim_tick) before D1 is down
constexpr uint32_t TX_DEADLINE_MS = 700;    // W's answer to a unicast WIRE_OUT; after it: no ack
// What the wire reports to the stack as received signal strength. The stack derives a neighbour's link cost from RSSI
// (docs/routing-research.md): -60 was cost 4, beaten by ordinary radio neighbours; -10 is the best cost.
constexpr int8_t WIRE_RSSI = -10;

// Channel split (design section 13): the radio works on another channel while the stack still believes the network's
// one, so this unit and the house mesh cannot hear each other and everything goes over the wire. Active only while the
// wire is on, so the unit boots, rejoins and falls back on the house channel.
std::atomic<uint8_t> g_split{0}, g_split_on{0}, g_house{0};  // requested, active (0 = off), the channel it replaces
// Prefer mode (routing-research.md): while wire is on and link is up, drop radio NWK control/broadcast frames weaker
// than -g_prefer_rssi dBm (0 = off) while still passing unicast NWK data and child/join MAC frames.
// Auto-drop peer radio frames: while wire is on and link is up, drop over-the-air frames from active Zwire peers so
// weak radio copies never race or pollute the -10 dBm wire link.
std::atomic<uint8_t> g_prefer_rssi{0};
std::atomic<bool> g_drop_peer{false};

std::atomic<bool> g_deaf{false}, g_enabled{false}, g_isolate{false};
std::atomic<uint8_t> g_peer_n{0};
std::atomic<uint32_t> g_peer_slot[zl::MAX_PEERS];  // packed: low 16 = short_addr, bits 16..23 = PeerEntry.flags
std::atomic<uint32_t> g_last_peer{0};
std::atomic<bool> g_d1_ok{false};
std::atomic<uint32_t> g_stat[64];
int g_lqi = 60;
int g_d1 = 1;
shim_send_t g_send;
QueueHandle_t g_txq, g_injq, g_doneq;
struct InjItem { uint8_t len, lqi; uint8_t psdu[127]; };
struct Done { uint16_t seq; uint8_t result; };

struct TxItem {
  ezb_radio_frame_t *frame;  // the stack's frame, completed when the other unit acknowledges
  uint8_t len;
  bool ar;       // ACK requested
  bool bcast;    // broadcast: wire copy, and the real radio still transmits it unless `solo`
  bool solo;     // deaf mode: this broadcast goes over the wire only, so this side completes it
  uint8_t seq;   // MAC sequence number, for the synthetic MAC ACK
  uint8_t psdu[127];
};

uint32_t now_ms() { return (uint32_t) (esp_timer_get_time() / 1000); }
bool link_up() { return g_peer_n > 0 && g_last_peer != 0 && (now_ms() - g_last_peer) < LINK_TIMEOUT_MS && g_d1_ok.load(); }
bool is_peer(uint16_t addr) {
  if (addr >= 0xFFF8) return false;
  uint8_t n = g_peer_n;
  for (uint8_t i = 0; i < n; i++)
    if ((uint16_t) (g_peer_slot[i] & 0xFFFF) == addr) return true;
  return false;
}
uint16_t first_peer() {
  uint8_t n = g_peer_n;
  return n ? (uint16_t) (g_peer_slot[0] & 0xFFFF) : 0xFFFF;
}
uint16_t house_peer() {
  uint8_t n = g_peer_n;
  for (uint8_t i = 0; i < n; i++) {
    uint32_t v = g_peer_slot[i];
    if (((v >> 16) & zl::PF_HOUSE) && (uint16_t) (v & 0xFFFF) < 0xFFF8) return (uint16_t) (v & 0xFFFF);
  }
  return 0xFFFF;
}

struct Mac {
  bool ok = false;
  bool ar = false;
  uint8_t dmode = 0, smode = 0, seq = 0;
  uint16_t dst = 0, src = 0;
  uint8_t hdr = 0;  // length of the MAC header: the NWK header starts here
};
Mac parse_mac(const uint8_t *p, uint8_t len) {
  Mac m;
  if (len < 5) return m;
  uint16_t fcf = p[0] | (p[1] << 8);
  m.seq = p[2];
  m.ar = fcf & 0x20;
  m.dmode = (fcf >> 10) & 3;
  m.smode = (fcf >> 14) & 3;
  uint8_t i = 3;
  if (m.dmode == 2) {
    if (len < i + 4) return m;
    m.dst = p[i + 2] | (p[i + 3] << 8);
    i += 4;
  } else if (m.dmode == 3) {
    i += 10;
  }
  if (m.smode != 0) {
    if (!(fcf & 0x40)) i += 2;  // source PAN present unless PAN-id compression
    if (m.smode == 2 && len >= i + 2) m.src = p[i] | (p[i + 1] << 8);
    i += (m.smode == 2) ? 2 : (m.smode == 3 ? 8 : 0);
  }
  m.hdr = i;
  m.ok = true;
  return m;
}

// Counts frames that cross the wire but are neither from nor to the pair itself at the network layer: traffic of
// other devices that the pair forwards for the mesh. 45 = count, 46/47 = network source / destination of the last one.
void note_transit(const uint8_t *p, uint8_t len) {
  Mac m = parse_mac(p, len);
  if (!m.ok || (p[0] & 7) != 1 || len < m.hdr + 8) return;  // MAC data frames only
  const uint8_t *n = p + m.hdr;
  if ((n[0] & 3) != 0 && (n[0] & 3) != 1) return;  // NWK data or command
  uint16_t dst = n[2] | (n[3] << 8), src = n[4] | (n[5] << 8);
  uint16_t own = ezb_nwk_get_short_address();
  if (dst >= 0xFFF8) return;  // broadcasts are mesh chatter
  if (dst != own && src != own && !is_peer(dst) && !is_peer(src)) {
    g_stat[45]++;
    g_stat[46] = src;
    g_stat[47] = dst;
  }
}

void kid_wire(const uint8_t *p, uint8_t len);

// "trace on" in the shell: one line per frame to or from this unit or the coordinator (network addresses), telling
// which way it went. Printed to the console only; NWK payloads are encrypted and not printed.
std::atomic<bool> g_trace{false};  // enable via shell "trace on" for per-frame diagnostics
void trace(const char *way, const uint8_t *p, uint8_t len) {
  if (!g_trace) return;
  Mac m = parse_mac(p, len);
  if (!m.ok || (p[0] & 7) == 2) return;  // no ACKs
  uint16_t own = ezb_nwk_get_short_address();
  if ((p[0] & 7) != 1 || len < m.hdr + 8) {
    printf("T %s mac type=%u %04x>%04x cmd=%02x\n", way, p[0] & 7, m.src, m.dst, len > m.hdr ? p[m.hdr] : 0);
    return;
  }
  const uint8_t *n = p + m.hdr;
  uint16_t dst = n[2] | (n[3] << 8), src = n[4] | (n[5] << 8);
  if (dst != own && src != own && dst != 0 && src != 0) return;
  printf("T %s mac %04x>%04x nwk%s %04x>%04x radius=%u seq=%u len=%u\n", way, m.src, m.dst, (n[0] & 3) == 1 ? "cmd" : "data",
         src, dst, n[6], n[7], len);
}

// Hand a frame that arrived over the wire to the Zigbee stack, as if the radio had received it.
void inject(const InjItem &it) {
  static uint8_t buf[128];
  static ezb_radio_frame_t f;
  memcpy(buf, it.psdu, it.len);
  memset(&f, 0, sizeof(f));
  f.psdu = buf;
  f.length = it.len;
  f.channel = ezb_nwk_get_current_channel();
  f.info.rx.timestamp = (uint64_t) esp_timer_get_time();
  f.info.rx.rssi = WIRE_RSSI;
  f.info.rx.lqi = it.lqi;
  if (!esp_zigbee_lock_acquire(200 / portTICK_PERIOD_MS)) {
    g_stat[15]++;  // could not take the stack lock: the frame was acknowledged but not delivered
    return;
  }
  kid_wire(buf, it.len);
  trace("wire-in", buf, it.len);
  __real_ezb_plat_radio_receive_done(&f, EZB_ERR_NONE);
  esp_zigbee_lock_release();
}

void ping_cb(const ezb_zdo_ieee_addr_req_result_t *r, void *) {
  g_stat[12] = (uint32_t) r->error;
  if (r->error == EZB_ERR_NONE && r->rsp != nullptr) g_stat[8]++;
  else g_stat[9]++;
}

void complete(const TxItem &it, ezb_err_t err) {
  static uint8_t ackbuf[5];
  static ezb_radio_frame_t ack;
  while (!esp_zigbee_lock_acquire(500 / portTICK_PERIOD_MS)) {
  }
  ezb_plat_radio_transmit_started(it.frame);
  if (err == EZB_ERR_NONE && it.ar) {
    ackbuf[0] = 0x02; ackbuf[1] = 0x00; ackbuf[2] = it.seq; ackbuf[3] = 0; ackbuf[4] = 0;
    memset(&ack, 0, sizeof(ack));
    ack.psdu = ackbuf;
    ack.length = 5;
    ack.channel = ezb_nwk_get_current_channel();
    ack.info.rx.lqi = (uint8_t) g_lqi;
    ack.info.rx.rssi = WIRE_RSSI;
    __real_ezb_plat_radio_transmit_done(it.frame, &ack, err);
  } else {
    __real_ezb_plat_radio_transmit_done(it.frame, nullptr, err);
  }
  esp_zigbee_lock_release();
}

// One unicast WIRE_OUT is outstanding at a time; broadcasts get no TX_DONE.
void send_frame(const TxItem &it) {
  static uint16_t next_seq = 1;
  uint16_t seq = next_seq++;
  uint8_t p[1 + 127];
  p[0] = (it.ar ? zl::O_AR : 0) | (it.bcast ? zl::O_BCAST : 0);
  memcpy(p + 1, it.psdu, it.len);
  xQueueReset(g_doneq);
  g_send(zl::WIRE_OUT, seq, p, 1 + it.len);
  if (it.bcast) {
    if (it.solo) complete(it, EZB_ERR_NONE);
    return;
  }
  uint32_t t0 = now_ms();
  while (now_ms() - t0 < TX_DEADLINE_MS && link_up()) {
    Done d;
    if (xQueueReceive(g_doneq, &d, 20 / portTICK_PERIOD_MS) == pdTRUE && d.seq == seq) {
      complete(it, d.result == 0 ? EZB_ERR_NONE : EZB_ERR_MAC_NO_ACK);
      return;
    }
  }
  complete(it, EZB_ERR_MAC_NO_ACK);
}

void tx_task(void *) {
  TxItem it;
  for (;;) {
    if (xQueueReceive(g_txq, &it, portMAX_DELAY) != pdTRUE) continue;
    if (link_up()) {
      send_frame(it);
    } else if (!it.bcast || it.solo) {
      g_stat[13]++;  // link down when the frame came off the queue
      complete(it, EZB_ERR_MAC_NO_ACK);
    }
  }
}

void inject_task(void *) {
  InjItem ij;
  for (;;)
    if (xQueueReceive(g_injq, &ij, portMAX_DELAY) == pdTRUE) inject(ij);
}

// Child diagnostics (v16): what the radio does around sleepy children. Event ring, newest last.
// kinds: R = data request heard (a child polling us), r = same from a source with a long address (low 16 bits),
// A = association request heard, S = association response sent, D = unicast data frame sent over the radio to a non-peer
// destination, C = other MAC command sent. res (after D/S/C): + = acknowledged by the receiver, - = no acknowledgement.
// 52 = data requests heard, 53 = source of the last one, 54 = unicast data frames sent over the radio,
// 55 = radio sends acknowledged, 56 = radio sends not acknowledged, 57 = last send error code,
// 58 = association requests heard, 59 = association responses sent, 60 = data frames sent to the last poller's address,
// 61 = wire frames received for the last poller's address, 62 = wire frames received for anybody but the pair.
struct KidEv {
  uint32_t t;
  const ezb_radio_frame_t *f;
  uint16_t a;
  uint16_t b;
  char k;
  char res;
};
KidEv g_kev[12];
std::atomic<uint32_t> g_kev_n{0};

void kid_log(char k, uint16_t a, const ezb_radio_frame_t *f, uint16_t b = 0) {
  uint32_t i = g_kev_n++ % 12;
  g_kev[i].t = now_ms();
  g_kev[i].f = f;
  g_kev[i].a = a;
  g_kev[i].b = b;
  g_kev[i].k = k;
  g_kev[i].res = ' ';
}

void kid_rx(const uint8_t *p, uint8_t len) {
  if (len < 6 || (p[0] & 7) != 3) return;
  Mac m = parse_mac(p, len);
  if (!m.ok || len <= m.hdr) return;
  uint8_t cmd = p[m.hdr];
  uint16_t a = (m.smode == 2) ? m.src : (m.smode == 3 && len >= 10 ? (uint16_t) (p[m.hdr - 8] | (p[m.hdr - 7] << 8)) : 0);
  if (cmd == 0x04) {
    g_stat[52]++;
    g_stat[53] = a;
    static uint16_t last_a = 0;
    static uint32_t last_t = 0;
    uint32_t t = now_ms();
    if (a != last_a || t - last_t > 5000) kid_log(m.smode == 2 ? 'R' : 'r', a, nullptr);  // a poll flood must not bury the rest
    last_a = a;
    last_t = t;
  } else if (cmd == 0x01) {
    g_stat[58]++;
    kid_log('A', a, nullptr);
  }
}

void kid_tx(const ezb_radio_frame_t *frame) {
  const uint8_t *p = frame->psdu;
  uint8_t len = frame->length;
  Mac m = parse_mac(p, len);
  if (!m.ok || m.dmode == 0) return;
  uint16_t a = (m.dmode == 2) ? m.dst : (m.dmode == 3 && len >= 9 ? (uint16_t) (p[5] | (p[6] << 8)) : 0);
  if ((p[0] & 7) == 1 && m.dmode == 2 && m.dst < 0xFFF8 && m.ar) {
    g_stat[54]++;
    if (a == (uint16_t) g_stat[53]) g_stat[60]++;  // 60: data frames sent to the address of the last poller
    kid_log('D', a, frame);
  } else if ((p[0] & 7) == 3 && len > m.hdr) {
    if (p[m.hdr] == 0x02) {
      g_stat[59]++;
      kid_log('S', a, frame);
    } else if (m.dst < 0xFFF8) {
      kid_log('C', a, frame);
    }
  }
}

// A frame that arrived over the wire for somebody who is neither this unit nor its peer (62), and for the address of
// the last poller (61). Logged as W<network source>><network destination>.
void kid_wire(const uint8_t *p, uint8_t len) {
  Mac m = parse_mac(p, len);
  if (!m.ok || (p[0] & 7) != 1 || len < m.hdr + 8) return;
  const uint8_t *n = p + m.hdr;
  if ((n[0] & 3) > 1) return;
  uint16_t dst = n[2] | (n[3] << 8), src = n[4] | (n[5] << 8);
  if (dst >= 0xFFF8 || dst == ezb_nwk_get_short_address() || is_peer(dst)) return;
  g_stat[62]++;
  if (dst == (uint16_t) g_stat[53]) g_stat[61]++;
  kid_log('W', dst, nullptr, src);
}

void kid_done(const ezb_radio_frame_t *frame, ezb_err_t err) {
  bool ok = err == EZB_ERR_NONE;
  if (!ok) g_stat[57] = (uint32_t) err;
  for (int i = 0; i < 12; i++) {
    if (g_kev[i].f == frame && g_kev[i].res == ' ') {
      g_kev[i].res = ok ? '+' : '-';
      if (g_kev[i].k == 'D') g_stat[ok ? 55 : 56]++;
      g_kev[i].f = nullptr;
      return;
    }
  }
}

}  // namespace

bool deaf_far(uint16_t dst);  // defined with the deaf-mode state below
bool split_far(uint16_t dst);  // coordinator and routers learned while on the house channel

extern "C" ezb_err_t __wrap_ezb_plat_radio_transmit(ezb_radio_frame_t *frame) {
  if (g_enabled && link_up() && frame != nullptr && frame->length <= 127) {
    Mac m = parse_mac(frame->psdu, frame->length);
    bool to_peer = m.ok && m.dmode == 2 && is_peer(m.dst);
    uint16_t hpeer = house_peer();
    // Deaf or channel-split mode: a frame whose next hop is the coordinator or a house router would leave over the
    // (marginal or wrong-channel) radio; send it over the wire to a house-channel peer instead, rewriting the radio
    // destination, and let that peer route it on.
    bool far = !to_peer && (g_deaf || g_split_on) && m.ok && m.dmode == 2 && hpeer < 0xFFF8 && m.dst < 0xFFF8 &&
               (frame->psdu[0] & 7) == 1 && (g_deaf ? deaf_far(m.dst) : split_far(m.dst));
    if (to_peer || far) {
      TxItem it;
      it.frame = frame;
      it.len = frame->length;
      it.ar = m.ar;
      it.bcast = false;
      it.solo = false;
      it.seq = m.seq;
      memcpy(it.psdu, frame->psdu, it.len);
      if (far) {
        it.psdu[5] = hpeer & 0xFF;
        it.psdu[6] = hpeer >> 8;
        g_stat[63]++;
      }
      if (xQueueSend(g_txq, &it, 0) == pdTRUE) {
        trace("wire-out", it.psdu, it.len);
        note_transit(it.psdu, it.len);
        return EZB_ERR_NONE;
      }
    } else if (m.ok && m.dmode == 2 && m.dst >= 0xFFF8) {
      TxItem it;
      it.frame = frame;
      it.len = frame->length;
      it.ar = false;
      it.bcast = true;
      // Deaf mode: a real mesh router that hears this unit's broadcasts keeps it as a direct neighbour and sends to it over
      // the air, where this unit drops it. At a really remote spot neither side hears the other: network broadcasts (MAC
      // data) go over the wire only. Beacons and join traffic are not MAC data broadcasts and still use the radio.
      it.solo = g_deaf && (frame->psdu[0] & 7) == 1;
      it.seq = m.seq;
      memcpy(it.psdu, frame->psdu, it.len);
      trace(it.solo ? "wire-only-bcast" : "wire-copy", it.psdu, it.len);
      if (xQueueSend(g_txq, &it, 0) == pdTRUE && it.solo) return EZB_ERR_NONE;  // else the radio below sends it
    }
  }
  if (frame != nullptr && frame->length <= 127) kid_tx(frame), trace("radio-out", frame->psdu, frame->length);
  if (g_split_on && frame != nullptr && frame->channel == g_house) frame->channel = g_split_on;
  return __real_ezb_plat_radio_transmit(frame);
}

extern "C" ezb_err_t __wrap_ezb_plat_radio_receive(uint8_t channel) {
  if (g_split_on && channel == g_house) channel = g_split_on;
  return __real_ezb_plat_radio_receive(channel);
}

extern "C" void __wrap_ezb_plat_radio_transmit_done(ezb_radio_frame_t *frame, ezb_radio_frame_t *ack_frame, ezb_err_t error) {
  kid_done(frame, error);
  if (g_split_on && frame != nullptr && frame->channel == g_split_on) frame->channel = g_house;
  if (g_split_on && ack_frame != nullptr && ack_frame->channel == g_split_on) ack_frame->channel = g_house;
  __real_ezb_plat_radio_transmit_done(frame, ack_frame, error);
}

// What the radio itself hears (deafness test): 48 = frames received, 49 = router-to-router broadcasts (radius 1,
// mostly the periodic link-status frames) with the per-source counts in g_hear.
struct Hear {
  uint16_t src;
  uint32_t n;
};
Hear g_hear[8];

uint16_t g_house_routers[64];
void note_house_router(uint16_t src) {
  if (!src || is_peer(src)) return;
  for (int i = 0; i < 64; i++) {
    if (g_house_routers[i] == src) return;
    if (!g_house_routers[i]) { g_house_routers[i] = src; return; }
  }
}

void note_hear(const uint8_t *p, uint8_t len) {
  g_stat[48]++;
  Mac m = parse_mac(p, len);
  if (!m.ok || (p[0] & 7) != 1 || len < m.hdr + 8) return;
  const uint8_t *n = p + m.hdr;
  if ((n[0] & 3) != 1) return;  // NWK command frames only
  uint16_t dst = n[2] | (n[3] << 8), src = n[4] | (n[5] << 8);
  if (dst != 0xFFFC || n[6] != 1) return;
  g_stat[49]++;
  if (!g_split_on) note_house_router(src);
  for (int i = 0; i < 8; i++) {
    if (g_hear[i].src == src) { g_hear[i].n++; return; }
    if (g_hear[i].src == 0) { g_hear[i].src = src; g_hear[i].n = 1; return; }
  }
}

void shim_hear(char *buf, size_t sz) {
  uint8_t pr = g_prefer_rssi.load();
  int o = snprintf(buf, sz, "split=%u/%u pref=%d dp=%d deaf=%d dropped=%u routers=%u rx=%u ls=%u |", (unsigned) g_split_on,
                   (unsigned) g_split, pr ? -(int) pr : 0, (int) g_drop_peer.load(), (int) g_deaf, (unsigned) g_stat[50],
                   (unsigned) g_stat[51], (unsigned) g_stat[48], (unsigned) g_stat[49]);
  for (int i = 0; i < 8; i++)
    if (g_hear[i].src && o > 0 && (size_t) o + 14 < sz) o += snprintf(buf + o, sz - o, " %04x:%u", g_hear[i].src, (unsigned) g_hear[i].n);
}

void shim_kids(char *buf, size_t sz) {
  int o = snprintf(buf, sz, "rq=%u src=%04x d=%u ok=%u no=%u e=%u ar=%u as=%u dk=%u wk=%u w=%u rr=%u |", (unsigned) g_stat[52],
                   (unsigned) g_stat[53], (unsigned) g_stat[54], (unsigned) g_stat[55], (unsigned) g_stat[56], (unsigned) g_stat[57],
                   (unsigned) g_stat[58], (unsigned) g_stat[59], (unsigned) g_stat[60], (unsigned) g_stat[61], (unsigned) g_stat[62], (unsigned) g_stat[63]);
  uint32_t n = g_kev_n, now = now_ms();
  for (uint32_t j = n > 12 ? n - 12 : 0; j < n; j++) {
    const KidEv &e = g_kev[j % 12];
    if (o <= 0 || (size_t) o + 24 >= sz) break;
    if (e.k == 'W') o += snprintf(buf + o, sz - o, " W%04x>%04x-%us", e.b, e.a, (unsigned) ((now - e.t) / 1000));
    else o += snprintf(buf + o, sz - o, " %c%04x%c-%us", e.k, e.a, e.res, (unsigned) ((now - e.t) / 1000));
  }
}

static void kids_reset() {
  for (int i = 52; i < 64; i++) g_stat[i] = 0;
  g_kev_n = 0;
}

static void hear_reset() {
  for (int i = 0; i < 8; i++) { g_hear[i].src = 0; g_hear[i].n = 0; }
  g_stat[48] = 0;
  g_stat[49] = 0;
}

// Deaf mode (test): the radio ignores the real mesh, so the wire is the only way in. Routers are recognised by their
// periodic link-status broadcast (NWK destination 0xFFFC, radius 1: end devices never send one); once learned, every
// frame they send is dropped, and so are beacons and the peer's own radio frames. Frames that arrive over the wire do
// not pass through here, and neither do a joining device or the children of this unit (they are not routers).
// 50 = frames dropped, 51 = routers learned.
uint16_t g_deaf_routers[32];

// True for the coordinator and for every router learned as part of the real mesh.
bool deaf_far(uint16_t dst) {
  if (dst == 0) return true;
  for (int i = 0; i < 32 && g_deaf_routers[i]; i++)
    if (g_deaf_routers[i] == dst) return true;
  return false;
}

// True for the coordinator and for every router learned via link-status while on the house channel (never far-side
// devices on the split channel).
bool split_far(uint16_t dst) {
  if (dst == 0) return true;
  for (int i = 0; i < 64 && g_house_routers[i]; i++)
    if (g_house_routers[i] == dst) return true;
  return false;
}

bool deaf_drop(const uint8_t *p, uint8_t len) {
  if ((p[0] & 7) == 0) return true;  // beacons: this unit is a router and needs none
  Mac m = parse_mac(p, len);
  if (!m.ok || m.smode != 2) return false;
  if (is_peer(m.src)) return true;
  if (m.src == 0) return true;  // the coordinator: 0 also marks a free slot below, so it cannot be learned there
  bool known = false;
  for (int i = 0; i < 32 && g_deaf_routers[i]; i++)
    if (g_deaf_routers[i] == m.src) { known = true; break; }
  if (!known && (p[0] & 7) == 1 && m.dmode == 2 && m.dst >= 0xFFF8 && len >= m.hdr + 8) {
    const uint8_t *n = p + m.hdr;
    uint16_t ndst = n[2] | (n[3] << 8);
    if ((n[0] & 3) == 1 && ndst == 0xFFFC && n[6] == 1) {
      for (int i = 0; i < 32; i++)
        if (!g_deaf_routers[i]) { g_deaf_routers[i] = m.src; g_stat[51]++; break; }
      known = true;
    }
  }
  return known;
}

bool prefer_drop(const ezb_radio_frame_t *frame) {
  uint8_t pr = g_prefer_rssi.load();
  if (!pr || frame->info.rx.rssi >= -(int) pr) return false;
  const uint8_t *p = frame->psdu;
  uint8_t len = frame->length;
  Mac m = parse_mac(p, len);
  if (!m.ok || (p[0] & 7) != 1 || len < m.hdr + 8) return false;
  if (m.smode == 2 && is_peer(m.src)) return false;  // peer frames are handled by isolate / drop_peer
  const uint8_t *n = p + m.hdr;
  uint8_t nwk_type = n[0] & 3;
  uint16_t ndst = n[2] | (n[3] << 8);
  return nwk_type == 1 || ndst >= 0xFFF8;
}

extern "C" void __wrap_ezb_plat_radio_receive_done(ezb_radio_frame_t *frame, ezb_err_t error) {
  if (g_split_on && frame != nullptr && frame->channel == g_split_on) frame->channel = g_house;
  if (frame != nullptr && error == EZB_ERR_NONE) {
    note_hear(frame->psdu, frame->length);
    kid_rx(frame->psdu, frame->length);
  }
  if ((g_isolate || g_drop_peer) && g_enabled && link_up() && error == EZB_ERR_NONE && frame != nullptr) {
    Mac m = parse_mac(frame->psdu, frame->length);
    if (m.ok && m.smode == 2 && is_peer(m.src)) {
      g_stat[5]++;
      return;
    }
  }
  if (g_deaf && g_enabled && link_up() && error == EZB_ERR_NONE && frame != nullptr &&
      deaf_drop(frame->psdu, frame->length)) {
    g_stat[50]++;
    Mac dm = parse_mac(frame->psdu, frame->length);
    if (dm.ok && dm.dst == ezb_nwk_get_short_address()) trace("radio-dropped", frame->psdu, frame->length);
    return;
  }
  if (g_prefer_rssi && g_enabled && link_up() && error == EZB_ERR_NONE && frame != nullptr && prefer_drop(frame)) {
    g_stat[50]++;
    return;
  }
  if (frame != nullptr && error == EZB_ERR_NONE) {
    Mac rm = parse_mac(frame->psdu, frame->length);
    if (rm.ok && rm.dst == ezb_nwk_get_short_address()) trace("radio-in", frame->psdu, frame->length);
  }
  __real_ezb_plat_radio_receive_done(frame, error);
}

void shim_init(shim_send_t send, int d1_gpio) {
  g_send = send;
  g_d1 = d1_gpio;
  g_d1_ok = gpio_get_level((gpio_num_t) g_d1) != 0;
  g_txq = xQueueCreate(8, sizeof(TxItem));
  g_injq = xQueueCreate(32, sizeof(InjItem));
  g_doneq = xQueueCreate(4, sizeof(Done));
  xTaskCreate(inject_task, "zwire_inj", 4096, nullptr, 7, nullptr);
  xTaskCreate(tx_task, "zwire_tx", 4096, nullptr, 7, nullptr);
}
void shim_set_peers(const zl::PeerEntry *peers, uint8_t count) {
  if (count > zl::MAX_PEERS) count = zl::MAX_PEERS;
  uint8_t out = 0;
  for (uint8_t i = 0; i < count; i++) {
    if (peers[i].short_addr < 0xFFF8) {
      g_peer_slot[out++] = (uint32_t) peers[i].short_addr | ((uint32_t) peers[i].flags << 16);
    }
  }
  g_peer_n = out;
  g_last_peer = now_ms();
}
void shim_wire_in(uint8_t lqi, const uint8_t *psdu, uint8_t len) {
  if (!g_enabled || !g_d1_ok.load() || len > 127) return;
  note_transit(psdu, len);
  InjItem ij;
  ij.len = len;
  ij.lqi = lqi;
  g_lqi = lqi;
  memcpy(ij.psdu, psdu, len);
  if (xQueueSend(g_injq, &ij, 0) != pdTRUE) g_stat[14]++;  // inject queue full
}
void shim_tx_done(uint16_t seq, uint8_t result) {
  Done d{seq, result};
  xQueueSend(g_doneq, &d, 0);
}
void shim_set_enabled(bool on) {
  if (on && !g_enabled) {
    for (int i : {5, 8, 9, 12, 13, 14, 15, 45, 46, 47}) g_stat[i] = 0;  // fresh counters for each run
  }
  g_enabled = on;
  if (!on) g_deaf = false;
}
void shim_set_isolate(bool on) { g_isolate = on; }
void shim_set_trace(bool on) { g_trace = on; }
void shim_set_deaf(bool on) {
  if (on && !g_deaf) {
    for (int i = 0; i < 32; i++) g_deaf_routers[i] = 0;
    g_stat[50] = 0;
    g_stat[51] = 0;
  }
  g_deaf = on;
}
// Deaf and channel-split modes: the coordinator may hold a stale radio source route to this unit, which dies in the
// deaf filter or on the wrong channel. A unicast from here over the wire updates the coordinator's route record to go
// through our peer, so one is sent soon after the mode comes on and every 30 s after that. Its answer is not counted.
static void keep_route() {
  static uint32_t next = 0;
  if (!(g_deaf || g_split_on) || !link_up()) {
    next = now_ms() + 5000;
    return;
  }
  if ((int32_t) (now_ms() - next) < 0) return;
  next = now_ms() + 30000;
  ezb_zdo_ieee_addr_req_t req;
  memset(&req, 0, sizeof(req));
  req.dst_nwk_addr = 0x0000;
  req.field.nwk_addr_of_interest = 0x0000;
  if (!esp_zigbee_lock_acquire(50 / portTICK_PERIOD_MS)) return;
  ezb_zdo_ieee_addr_req(&req);
  esp_zigbee_lock_release();
}
// Retunes the radio when the split starts or stops; the stack itself only sets the channel when it next transmits.
static void split_tick() {
  uint8_t want = (g_split && g_enabled && link_up()) ? g_split.load() : 0;
  if (want == g_split_on) return;
  if (!esp_zigbee_lock_acquire(100 / portTICK_PERIOD_MS)) return;
  uint8_t house = g_split_on ? g_house.load() : ezb_nwk_get_current_channel();
  if (house >= 11 && house <= 26) {
    g_house = house;
    g_split_on = want;
    __real_ezb_plat_radio_receive(want ? want : house);
    ESP_LOGW("zwire", "channel split %s: radio on %u, network channel %u", want ? "on" : "off", want ? want : house, house);
  }
  esp_zigbee_lock_release();
}
void shim_set_split(uint8_t channel) { g_split = (channel >= 11 && channel <= 26) ? channel : 0; }
uint8_t shim_split() { return g_split; }
uint8_t shim_split_active() { return g_split_on; }
void shim_set_prefer_rssi(uint8_t abs_dbm) { g_prefer_rssi = (abs_dbm >= 30 && abs_dbm <= 100) ? abs_dbm : 0; }
uint8_t shim_prefer_rssi() { return g_prefer_rssi; }
void shim_set_drop_peer(bool on) { g_drop_peer = on; }
bool shim_drop_peer() { return g_drop_peer; }
void shim_tick() {
  static uint8_t s_d1_low_ticks = 0;
  static bool s_paused = false;
  keep_route();
  bool d1_raw = gpio_get_level((gpio_num_t) g_d1) != 0;
  if (d1_raw) {
    s_d1_low_ticks = 0;
    g_d1_ok = true;
  } else {
    if (s_d1_low_ticks < 255) s_d1_low_ticks++;
    if (s_d1_low_ticks >= D1_LOW_TICKS) g_d1_ok = false;
  }
  uint32_t peer_age = g_last_peer ? (now_ms() - g_last_peer) : LINK_TIMEOUT_MS;
  bool lost = !g_d1_ok.load() || peer_age >= LINK_TIMEOUT_MS;
  if (lost) {
    if (g_deaf || g_isolate || (g_enabled && !s_paused)) {
      g_deaf = false;
      g_isolate = false;
      s_paused = g_enabled.load();
      ESP_LOGW("zwire", "kill switch: wire paused, deaf/isolate off (d1=%d low_ticks=%u peer_age=%lums)",
               (int) d1_raw, (unsigned) s_d1_low_ticks, (unsigned long) peer_age);
    }
  } else if (s_paused) {
    s_paused = false;
    if (g_enabled) {
      ESP_LOGI("zwire", "link recovered: wire active again (d1=%d peer_age=%lums)",
               (int) d1_raw, (unsigned long) peer_age);
    }
  }
  split_tick();
}
bool shim_deaf() { return g_deaf; }
bool shim_enabled() { return g_enabled; }
bool shim_isolate() { return g_isolate; }
bool shim_link_up() { return link_up(); }
void shim_ping() { shim_ping_addr(first_peer()); }
void shim_ping_addr(uint16_t peer) {
  if (peer >= 0xFFF8) return;
  ezb_zdo_ieee_addr_req_t req;
  memset(&req, 0, sizeof(req));
  req.dst_nwk_addr = peer;
  req.field.nwk_addr_of_interest = peer;
  req.field.request_type = 0;
  req.cb = ping_cb;
  if (!esp_zigbee_lock_acquire(200 / portTICK_PERIOD_MS)) return;
  ezb_err_t e = ezb_zdo_ieee_addr_req(&req);
  esp_zigbee_lock_release();
  if (e != EZB_ERR_NONE) {
    g_stat[9]++;
    g_stat[12] = (uint32_t) e;
  }
}
void shim_reset_counters() {
  for (int i : {5, 8, 9, 12, 13, 14, 15, 45, 46, 47}) g_stat[i] = 0;
  kids_reset();
}
void shim_reset_hear() {
  hear_reset();
  kids_reset();
}
void shim_stats(uint32_t *out) {
  for (int i = 0; i < 64; i++) out[i] = g_stat[i];
  out[10] = ezb_nwk_get_short_address();
  out[11] = first_peer();
  out[24] = ezb_nwk_get_current_channel();
}
