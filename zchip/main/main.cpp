// Zwire Z chip: the Zigbee router of the two-chip unit (DEV-908), flashed and supervised by W. No Wi-Fi.
// shim.cpp is the radio side of the bridge; this file is the data link to W (D6/D7), the health signals (D0 heartbeat,
// HELLO, STATS), the console and line shell (D8/D9) and the Zigbee start-up.
// The stack calls follow ESPHome 2026.12.2's ESP32 Zigbee component (same library as unit A).
#include <atomic>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "driver/gpio.h"
#include "driver/uart.h"
#include "driver/uart_vfs.h"
#include "esp_core_dump.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_zigbee.h"
#include "ezbee/bdb.h"
#include "ezbee/nwk.h"
#include "ezbee/zha.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "shim.h"
#include "zwire_link.h"

#define PIN_LED 15       // on-board LED, lit when driven low
#define PIN_ALIVE GPIO_NUM_0    // D0, 1 Hz heartbeat to W
#define PIN_D1 GPIO_NUM_1       // W's "forwarding" line
#define PIN_RF_POWER GPIO_NUM_3 // LOW powers the RF switch
#define PIN_RF_EXT GPIO_NUM_14  // HIGH selects the external antenna
#define DATA_UART UART_NUM_0    // D6 out (GPIO16), D7 in (GPIO17)
#define DIAG_UART UART_NUM_1    // console: D8 out (GPIO19), D9 in (GPIO20)
#define ENDPOINT 1
#define CHANNEL_MASK 0x07FFF800U  // channels 11-26
#define RETRY_MS 15000

static const char *TAG = "zwire_z";
static std::atomic<bool> s_joined{false};
static std::atomic<int64_t> s_armed_until{0};
static std::atomic<int64_t> s_mute_until{0};  // test: no heartbeat, HELLO or STATS, to see that W notices
static uint32_t s_boots;
static char s_app_id[17];
static uint8_t s_mac[8];
static zl::Decoder s_dec;
static SemaphoreHandle_t s_tx_mutex;

static uint32_t uptime_s() { return (uint32_t) (esp_timer_get_time() / 1000000); }
static bool armed() { return esp_timer_get_time() < s_armed_until; }

static void link_send(uint8_t type, uint16_t seq, const void *payload, size_t len) {
  if (esp_timer_get_time() < s_mute_until && (type == zl::HELLO || type == zl::STATS || type == zl::PONG)) return;
  static uint8_t buf[zl::MAX_WIRE];
  xSemaphoreTake(s_tx_mutex, portMAX_DELAY);
  size_t n = zl::encode(type, seq, payload, len, buf);
  if (n) uart_write_bytes(DATA_UART, buf, n);
  xSemaphoreGive(s_tx_mutex);
}

static void send_hello() {
  zl::Hello h = {};
  memcpy(h.app_id, s_app_id, 16);
  h.reset_reason = (uint8_t) esp_reset_reason();
  h.uptime_s = uptime_s();
  h.boots = s_boots;
  h.short_addr = s_joined ? ezb_nwk_get_short_address() : 0xFFFF;
  h.channel = s_joined ? ezb_nwk_get_current_channel() : 0;
  h.flags = (shim_enabled() ? zl::F_ENABLE : 0) | (shim_deaf() ? zl::F_DEAF : 0) | (shim_isolate() ? zl::F_ISOLATE : 0) |
            (s_joined ? zl::F_JOINED : 0) | (gpio_get_level(PIN_D1) ? zl::F_D1 : 0) | (armed() ? zl::F_ARMED : 0) |
            (shim_link_up() ? zl::F_LINK : 0) | (shim_split_active() ? zl::F_SPLIT : 0);
  memcpy(h.ieee, s_mac, 8);
  h.crc_errors = s_dec.errors;
  link_send(zl::HELLO, 0, &h, sizeof(h));
}

static void send_stats() {
  static uint8_t p[zl::N_STATS * 4 + 256 + 200];
  uint32_t st[zl::N_STATS];
  shim_stats(st);
  memcpy(p, st, sizeof(st));
  char *s = (char *) p + sizeof(st);
  shim_kids(s, 255);
  size_t a = strlen(s) + 1;
  shim_hear(s + a, 200);
  link_send(zl::STATS, 0, p, sizeof(st) + a + strlen(s + a) + 1);
}

// ---- commands, from the data link (CTRL) and from the console shell -------------------------------------------------
static void factory_reset() {
  ESP_LOGW(TAG, "factory reset: leaving the network, erasing Zigbee storage and the core dump");
  esp_core_dump_image_erase();
  if (!esp_zigbee_lock_acquire(pdMS_TO_TICKS(2000))) return;
  ezb_bdb_reset_via_local_action();  // sends the leave, erases the storage and restarts the stack
  esp_zigbee_lock_release();
}

static void do_op(uint8_t op, uint8_t arg) {
  switch (op) {
    case zl::OP_ENABLE: shim_set_enabled(arg); if (!arg) shim_set_isolate(false); break;
    case zl::OP_DEAF: shim_set_deaf(arg); break;
    case zl::OP_ISOLATE: shim_set_isolate(arg); break;
    case zl::OP_SPLIT:
      shim_set_split(arg);
      printf("split: requested %u (active only while the wire is on)\n", shim_split());
      break;
    case zl::OP_PREFER_RSSI:
      shim_set_prefer_rssi(arg);
      printf("prefer: %d dBm (active only while the wire is on)\n", shim_prefer_rssi() ? -(int) shim_prefer_rssi() : 0);
      break;
    case zl::OP_DROP_PEER:
      shim_set_drop_peer(arg != 0);
      printf("drop_peer: %d (active only while the wire is on)\n", (int) shim_drop_peer());
      break;
    case zl::OP_ALL_OFF:
      shim_set_enabled(false);
      shim_set_deaf(false);
      shim_set_isolate(false);
      shim_set_split(0);
      shim_set_prefer_rssi(0);
      shim_set_drop_peer(false);
      break;
    case zl::OP_PING_PEER: shim_ping(); return;
    case zl::OP_RESET_COUNTERS: shim_reset_counters(); return;
    case zl::OP_RESET_HEAR: shim_reset_hear(); return;
    case zl::OP_REBOOT: ESP_LOGW(TAG, "reboot requested"); vTaskDelay(pdMS_TO_TICKS(100)); esp_restart(); break;
    case zl::OP_FACTORY_RESET:
      if (armed()) factory_reset();
      else ESP_LOGW(TAG, "factory reset refused: not armed");
      break;
    case zl::OP_ARM:
      s_armed_until = arg ? esp_timer_get_time() + 60 * 1000000LL : 0;
      ESP_LOGI(TAG, "%s", arg ? "armed for 60 s" : "disarmed");
      break;
    default: ESP_LOGW(TAG, "unknown op %u", op); return;
  }
  send_hello();  // W's switches show Z's state: report it at once
}

static void print_neighbors() {
  if (!esp_zigbee_lock_acquire(pdMS_TO_TICKS(1000))) return;
  ezb_nwk_info_iterator_t it = EZB_NWK_INFO_ITERATOR_INIT;
  ezb_nwk_neighbor_info_t n;
  int count = 0;
  while (ezb_nwk_get_next_neighbor(&it, &n) == EZB_ERR_NONE) {
    printf("nbr %04x type=%u rel=%u lqi=%u rssi=%d cost=%u age=%u rxidle=%u\n", n.short_addr, n.device_type,
           n.relationship, n.lqi, n.rssi, n.outgoing_cost, n.age, n.rx_on_when_idle);
    count++;
    if (it == EZB_NWK_INFO_ITERATOR_EOT) break;
  }
  esp_zigbee_lock_release();
  printf("neighbors: %d\n", count);
}

static void print_routes() {
  if (!esp_zigbee_lock_acquire(pdMS_TO_TICKS(1000))) return;
  ezb_nwk_info_iterator_t it = EZB_NWK_INFO_ITERATOR_INIT;
  ezb_nwk_route_info_t r;
  int count = 0;
  while (ezb_nwk_get_next_route(&it, &r) == EZB_ERR_NONE) {
    printf("route %04x via %04x state=%u\n", r.dest_addr, r.next_hop_addr, r.flags.status);
    count++;
    if (it == EZB_NWK_INFO_ITERATOR_EOT) break;
  }
  esp_zigbee_lock_release();
  printf("routes: %d\n", count);
}

// Line shell on the console UART. Read-only commands are free; the rest need "arm" (60 s).
static void shell_line(const char *c) {
  if (!strcmp(c, "status")) {
    printf("status id=%s up=%lu boot=%lu reset=%d joined=%d nwk=%04x ch=%d wire=%d deaf=%d isolate=%d link=%d d1=%d "
           "armed=%d crc=%lu\n", s_app_id, (unsigned long) uptime_s(), (unsigned long) s_boots, (int) esp_reset_reason(),
           (int) s_joined, ezb_nwk_get_short_address(), ezb_nwk_get_current_channel(), shim_enabled(), shim_deaf(),
           shim_isolate(), shim_link_up(), gpio_get_level(PIN_D1), armed(), (unsigned long) s_dec.errors);
  } else if (!strcmp(c, "kids") || !strcmp(c, "hear")) {
    char b[255];
    if (c[0] == 'k') shim_kids(b, sizeof(b));
    else shim_hear(b, sizeof(b));
    printf("%s\n", b);
  } else if (!strcmp(c, "trace on") || !strcmp(c, "trace off")) {
    shim_set_trace(c[7] == 'n');
  } else if (!strncmp(c, "split ", 6)) {
    shim_set_split((uint8_t) atoi(c + 6));  // "split off" gives 0
    printf("split: requested %u (active only while the wire is on)\n", shim_split());
  } else if (!strncmp(c, "prefer ", 7)) {
    int v = atoi(c + 7);
    shim_set_prefer_rssi((uint8_t) (v < 0 ? -v : v));  // "prefer off" gives 0
    printf("prefer: %d dBm (active only while the wire is on)\n", shim_prefer_rssi() ? -(int) shim_prefer_rssi() : 0);
  } else if (!strcmp(c, "drop on") || !strcmp(c, "drop off")) {
    shim_set_drop_peer(c[5] == 'o' && c[6] == 'n');
    printf("drop_peer: %d (active only while the wire is on)\n", (int) shim_drop_peer());
  } else if (!strcmp(c, "ping0")) {
    shim_ping_addr(0x0000);
  } else if (!strcmp(c, "neighbors")) {
    print_neighbors();
  } else if (!strcmp(c, "routes")) {
    print_routes();
  } else if (!strcmp(c, "arm on") || !strcmp(c, "arm off")) {
    do_op(zl::OP_ARM, c[5] == 'n');
  } else if (!armed()) {
    printf("refused (not armed): %s\n", c);
  } else if (!strcmp(c, "reboot")) {
    do_op(zl::OP_REBOOT, 0);
  } else if (!strcmp(c, "factory-reset")) {
    do_op(zl::OP_FACTORY_RESET, 0);
  } else if (!strcmp(c, "mute")) {
    s_mute_until = esp_timer_get_time() + 30 * 1000000LL;
    printf("mute: no heartbeat and no HELLO for 30 s\n");
  } else if (!strcmp(c, "panic")) {
    abort();  // test of the silent panic reboot and the reset reason
  } else if (!strcmp(c, "wire on") || !strcmp(c, "wire off")) {
    do_op(zl::OP_ENABLE, c[6] == 'n');
  } else if (!strcmp(c, "deaf on") || !strcmp(c, "deaf off")) {
    do_op(zl::OP_DEAF, c[6] == 'n');
  } else {
    printf("unknown command: %s\n", c);
  }
}

static void shell_task(void *) {
  static char line[64];
  size_t n = 0;
  for (;;) {
    uint8_t b;
    if (uart_read_bytes(DIAG_UART, &b, 1, portMAX_DELAY) != 1) continue;
    if (b == '\n' || b == '\r') {
      line[n] = 0;
      if (n) shell_line(line);
      n = 0;
    } else if (b >= 32 && b < 127 && n < sizeof(line) - 1) {
      line[n++] = (char) b;
    }
  }
}

// ---- data link -----------------------------------------------------------------------------------------------------
static void data_task(void *) {
  static uint8_t buf[256];
  for (;;) {
    int got = uart_read_bytes(DATA_UART, buf, 1, portMAX_DELAY);  // wake on the first byte, then take what is there
    size_t more = 0;
    if (got == 1 && uart_get_buffered_data_len(DATA_UART, &more) == ESP_OK && more)
      got += uart_read_bytes(DATA_UART, buf + 1, more < sizeof(buf) - 1 ? more : sizeof(buf) - 1, 0);
    for (int i = 0; i < got; i++) {
      if (!s_dec.feed(buf[i])) continue;
      const uint8_t *p = s_dec.payload();
      uint16_t len = s_dec.len;
      switch (s_dec.type) {
        case zl::WIRE_IN:
          if (len > 1) shim_wire_in(p[0], p + 1, len - 1);
          break;
        case zl::TX_DONE:
          if (len >= 1) shim_tx_done(s_dec.seq, p[0]);
          break;
        case zl::PEER:
          if (len >= 1) {
            uint8_t n = p[0];
            if (len >= 1 + n * sizeof(zl::PeerEntry)) shim_set_peers((const zl::PeerEntry *) (p + 1), n);
          }
          break;
        case zl::CTRL:
          if (len >= 2) do_op(p[0], p[1]);
          break;
        case zl::PING:
          link_send(zl::PONG, s_dec.seq, p, len);
          break;
        case zl::HELLO_REQ:
          send_hello();
          break;
      }
    }
  }
}

// ---- Zigbee --------------------------------------------------------------------------------------------------------
static void steer_later(void *mode) {
  vTaskDelay(pdMS_TO_TICKS(RETRY_MS));
  esp_zigbee_lock_acquire(portMAX_DELAY);
  ezb_bdb_start_top_level_commissioning((ezb_bdb_comm_mode_mask_t) (uintptr_t) mode);
  esp_zigbee_lock_release();
  vTaskDelete(NULL);
}
static void retry(ezb_bdb_comm_mode_mask_t mode) {
  xTaskCreate(steer_later, "steer", 3072, (void *) (uintptr_t) mode, 2, NULL);
}

static bool on_signal(const ezb_app_signal_t *sig) {
  ezb_app_signal_type_t type = ezb_app_signal_get_type(sig);
  switch (type) {
    case EZB_ZDO_SIGNAL_SKIP_STARTUP:
      ezb_bdb_start_top_level_commissioning(EZB_BDB_MODE_INITIALIZATION);
      break;
    case EZB_BDB_SIGNAL_DEVICE_FIRST_START:
    case EZB_BDB_SIGNAL_DEVICE_REBOOT: {
      ezb_bdb_comm_status_t st = *((ezb_bdb_comm_status_t *) ezb_app_signal_get_params(sig));
      if (st != EZB_BDB_STATUS_SUCCESS) {
        ESP_LOGW(TAG, "start failed 0x%02x", st);
        retry(EZB_BDB_MODE_INITIALIZATION);
      } else if (ezb_bdb_is_factory_new()) {
        ezb_bdb_start_top_level_commissioning(EZB_BDB_MODE_NETWORK_STEERING);
      } else {
        s_joined = true;
        ESP_LOGI(TAG, "on the network, short 0x%04x channel %d", ezb_nwk_get_short_address(), ezb_nwk_get_current_channel());
      }
    } break;
    case EZB_BDB_SIGNAL_STEERING: {
      ezb_bdb_comm_status_t st = *((ezb_bdb_comm_status_t *) ezb_app_signal_get_params(sig));
      if (st == EZB_BDB_STATUS_SUCCESS) {
        s_joined = true;
        ESP_LOGI(TAG, "joined, short 0x%04x channel %d", ezb_nwk_get_short_address(), ezb_nwk_get_current_channel());
      } else {
        ESP_LOGI(TAG, "no network open to join (0x%02x), retrying", st);
        retry(EZB_BDB_MODE_NETWORK_STEERING);
      }
    } break;
    default:
      ESP_LOGD(TAG, "signal 0x%02x", type);
      break;
  }
  return true;
}

static void add_endpoint(void) {
  static const char manufacturer[] = "\x07" "domatic";  // ZCL strings: length byte first
  static const char model[] = "\x07" "zwire-z";
  ezb_af_device_desc_t dev = ezb_af_create_device_desc();
  ezb_zha_on_off_light_config_t cfg = EZB_ZHA_ON_OFF_LIGHT_CONFIG();
  cfg.basic_cfg.power_source = 1;  // mains
  ezb_af_ep_desc_t ep = ezb_zha_create_on_off_light(ENDPOINT, &cfg);
  ezb_zcl_cluster_desc_t basic = ezb_af_endpoint_get_cluster_desc(ep, EZB_ZCL_CLUSTER_ID_BASIC, EZB_ZCL_CLUSTER_SERVER);
  ezb_zcl_basic_cluster_desc_add_attr(basic, EZB_ZCL_ATTR_BASIC_MANUFACTURER_NAME_ID, manufacturer);
  ezb_zcl_basic_cluster_desc_add_attr(basic, EZB_ZCL_ATTR_BASIC_MODEL_IDENTIFIER_ID, model);
  ESP_ERROR_CHECK(ezb_af_device_add_endpoint_desc(dev, ep));
  ESP_ERROR_CHECK(ezb_af_device_desc_register(dev));
}

static void zigbee_task(void *arg) {
  esp_zigbee_config_t config = {};
  config.device_config.device_type = EZB_NWK_DEVICE_TYPE_ROUTER;
  config.device_config.install_code_policy = false;
  config.device_config.zczr_config.max_children = 20;
  config.platform_config.storage_partition_name = "nvs";
  config.platform_config.radio_config.radio_mode = ESP_ZIGBEE_RADIO_MODE_NATIVE;
  ESP_ERROR_CHECK(esp_zigbee_init(&config));
  ezb_bdb_set_router_rejoin_required(true);
  ezb_aps_secur_enable_distributed_security(false);
  ezb_nwk_set_min_join_lqi(32);
  ESP_ERROR_CHECK(ezb_app_signal_add_handler(on_signal));
  ESP_ERROR_CHECK(ezb_bdb_set_primary_channel_set(CHANNEL_MASK));
  add_endpoint();
  ESP_ERROR_CHECK(esp_zigbee_start(false));
  esp_zigbee_launch_mainloop();
  vTaskDelete(NULL);
}

extern "C" void app_main(void) {
  gpio_set_direction(PIN_RF_POWER, GPIO_MODE_OUTPUT);
  gpio_set_level(PIN_RF_POWER, 0);
  gpio_set_direction(PIN_RF_EXT, GPIO_MODE_OUTPUT);
  gpio_set_level(PIN_RF_EXT, 1);
  gpio_reset_pin(PIN_D1);
  gpio_set_direction(PIN_D1, GPIO_MODE_INPUT);
  gpio_set_pull_mode(PIN_D1, GPIO_PULLDOWN_ONLY);
  ESP_ERROR_CHECK(nvs_flash_init());
  nvs_handle_t h;
  if (nvs_open("zwire", NVS_READWRITE, &h) == ESP_OK) {
    nvs_get_u32(h, "boots", &s_boots);
    s_boots++;
    nvs_set_u32(h, "boots", s_boots);
    nvs_commit(h);
    nvs_close(h);
  }
  uint8_t sha[32] = {0};
  esp_partition_get_sha256(esp_ota_get_running_partition(), sha);
  esp_read_mac(s_mac, ESP_MAC_IEEE802154);
  for (int i = 0; i < 8; i++) snprintf(s_app_id + 2 * i, 3, "%02x", sha[i]);

  s_tx_mutex = xSemaphoreCreateMutex();
  uart_config_t cfg = {};
  cfg.baud_rate = zl::DATA_BAUD;
  cfg.data_bits = UART_DATA_8_BITS;
  cfg.parity = UART_PARITY_DISABLE;
  cfg.stop_bits = UART_STOP_BITS_1;
  cfg.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
  cfg.source_clk = UART_SCLK_DEFAULT;
  ESP_ERROR_CHECK(uart_driver_install(DATA_UART, 8192, 4096, 0, NULL, 0));
  ESP_ERROR_CHECK(uart_param_config(DATA_UART, &cfg));
  ESP_ERROR_CHECK(uart_set_pin(DATA_UART, 16, 17, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
  gpio_set_pull_mode(GPIO_NUM_17, GPIO_PULLUP_ONLY);
  ESP_ERROR_CHECK(uart_driver_install(DIAG_UART, 512, 0, 0, NULL, 0));  // console: already configured at boot
  uart_vfs_dev_use_driver(DIAG_UART);
  // set the pins here too: W's commands did not arrive on D9 with the console's own pin setup (2026-12-23)
  ESP_ERROR_CHECK(uart_set_pin(DIAG_UART, 19, 20, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
  gpio_set_pull_mode(GPIO_NUM_20, GPIO_PULLUP_ONLY);
  ESP_LOGI(TAG, "start id=%s boot=%lu reset=%d", s_app_id, (unsigned long) s_boots, (int) esp_reset_reason());

  shim_init(link_send, PIN_D1);
  xTaskCreate(data_task, "data", 6144, NULL, 8, NULL);
  xTaskCreate(shell_task, "shell", 4096, NULL, 3, NULL);
  xTaskCreate(zigbee_task, "zigbee", 8192, NULL, 5, NULL);

  gpio_set_direction((gpio_num_t) PIN_LED, GPIO_MODE_OUTPUT);
  gpio_set_direction(PIN_ALIVE, GPIO_MODE_OUTPUT);
  vTaskPrioritySet(NULL, 6);  // above the Zigbee task, so the health signals never stall behind it
  for (uint32_t n = 0;; n++) {  // every 100 ms
    if (esp_timer_get_time() >= s_mute_until) gpio_set_level(PIN_ALIVE, (n / 5) & 1);
    gpio_set_level((gpio_num_t) PIN_LED, s_joined ? 1 : ((n / 5) & 1));  // blinks until joined, then off
    shim_tick();
    if (n % 50 == 0) send_hello();
    if (n % 10 == 3) send_stats();
    vTaskDelay(pdMS_TO_TICKS(100));
  }
}
