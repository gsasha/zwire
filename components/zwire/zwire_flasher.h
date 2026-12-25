// W's flasher for the Z chip (DEV-908): the ESP32-C6 ROM serial protocol over D6/D7 (W's UART1, driven by zwire_w.h),
// D4/D5 drive Z's RESET/BOOT open-drain. Z's image is zwire_z_blob.h (zchip/build.sh). Called only from W's
// supervisor task; the data link task stays off the UART while `rom_owns_uart` is set.
#pragma once
#include <vector>
#include <cstring>
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "zwire_link.h"
#include "zwire_z_blob.h"

namespace zwf {
static const char *const TAG = "zflash";
constexpr uart_port_t UART = UART_NUM_1;
constexpr gpio_num_t PIN_RST = GPIO_NUM_22, PIN_BOOT = GPIO_NUM_23;  // D4 -> Z RESET pad, D5 -> Z BOOT pad
static char state[96] = "starting";
static volatile int progress = 0;
static volatile bool rom_owns_uart = false;

static void say(const char *s) {
  snprintf(state, sizeof(state), "%s", s);
  ESP_LOGI(TAG, "%s", s);
}
static void wait_ms(uint32_t ms) { vTaskDelay(pdMS_TO_TICKS(ms)); }
static void flush() { uart_flush_input(UART); }

// Open-drain: 1 = released (never driven high), 0 = pulled low. The level is set before the pin becomes an output.
static void pins_init() {
  static bool done = false;
  if (done) return;
  done = true;
  for (gpio_num_t p : {PIN_RST, PIN_BOOT}) {
    gpio_set_level(p, 1);
    gpio_set_direction(p, GPIO_MODE_OUTPUT_OD);
    gpio_set_pull_mode(p, GPIO_FLOATING);
  }
}
static void reset_run() {
  gpio_set_level(PIN_BOOT, 1);
  gpio_set_level(PIN_RST, 0);
  wait_ms(100);
  // Flush only while the flasher owns the UART. Otherwise the data link task is reading it, keeps the driver's read lock
  // (it has the higher priority) and the flush would wait for ever, with Z held in reset.
  if (rom_owns_uart) flush();
  gpio_set_level(PIN_RST, 1);
}
static void reset_rom() {
  gpio_set_level(PIN_BOOT, 0);
  gpio_set_level(PIN_RST, 0);
  wait_ms(100);
  gpio_set_level(PIN_RST, 1);
  wait_ms(150);
  gpio_set_level(PIN_BOOT, 1);
  flush();
}

static void slip_send(const std::vector<uint8_t> &p) {
  std::vector<uint8_t> f;
  f.reserve(p.size() + 32);
  f.push_back(0xC0);
  for (uint8_t b : p) {
    if (b == 0xC0) { f.push_back(0xDB); f.push_back(0xDC); }
    else if (b == 0xDB) { f.push_back(0xDB); f.push_back(0xDD); }
    else f.push_back(b);
  }
  f.push_back(0xC0);
  uart_write_bytes(UART, f.data(), f.size());
}
// One SLIP frame, or false on timeout.
static bool slip_recv(std::vector<uint8_t> &out, uint32_t timeout_ms) {
  out.clear();
  bool in = false, esc = false;
  uint32_t t0 = esphome::millis();
  while (esphome::millis() - t0 < timeout_ms) {
    uint8_t b;
    if (uart_read_bytes(UART, &b, 1, pdMS_TO_TICKS(2) + 1) != 1) continue;
    if (b == 0xC0) {
      if (in && !out.empty()) return true;
      in = true;
      out.clear();
      continue;
    }
    if (!in) continue;
    if (esc) { out.push_back(b == 0xDC ? 0xC0 : 0xDB); esc = false; }
    else if (b == 0xDB) esc = true;
    else out.push_back(b);
    if (out.size() > 512) return false;
  }
  return false;
}
static void put32(std::vector<uint8_t> &v, uint32_t x) {
  for (int i = 0; i < 4; i++) v.push_back((x >> (8 * i)) & 0xFF);
}
// Send a ROM command; on success `data` holds the response data (status bytes included).
static bool command(uint8_t op, const std::vector<uint8_t> &body, uint32_t checksum, std::vector<uint8_t> &data,
                    size_t status_at, uint32_t timeout_ms) {
  std::vector<uint8_t> p = {0x00, op, (uint8_t) (body.size() & 0xFF), (uint8_t) (body.size() >> 8)};
  put32(p, checksum);
  p.insert(p.end(), body.begin(), body.end());
  slip_send(p);
  std::vector<uint8_t> r;
  for (int i = 0; i < 12; i++) {
    if (!slip_recv(r, timeout_ms)) break;
    if (r.size() >= 8 && r[0] == 0x01 && r[1] == op) {
      data.assign(r.begin() + 8, r.end());
      if (data.size() > status_at && data[status_at] == 0) return true;
      ESP_LOGW(TAG, "command 0x%02x failed, status %u", op, data.size() > status_at ? data[status_at] : 255);
      return false;
    }
  }
  ESP_LOGW(TAG, "command 0x%02x: no answer", op);
  return false;
}
static bool simple(uint8_t op, const std::vector<uint8_t> &body, uint32_t timeout_ms = 3000) {
  std::vector<uint8_t> d;
  return command(op, body, 0, d, 0, timeout_ms);
}

// Diagnostic for a failed ROM sync: what Z's ROM prints (115200 on D6) after a reset, with both pad wirings.
static void probe() {
  uint32_t baud = 0;
  uart_get_baudrate(UART, &baud);
  uart_set_baudrate(UART, 115200);
  for (int c = 0; c < 5; c++) {
    gpio_num_t rst = c < 3 ? PIN_RST : PIN_BOOT, boot = c < 3 ? PIN_BOOT : PIN_RST;
    bool reset = c != 0, download = c == 2 || c == 4;
    gpio_set_level(boot, download ? 0 : 1);
    if (reset) { gpio_set_level(rst, 0); wait_ms(100); }
    flush();
    if (reset) gpio_set_level(rst, 1);
    char text[161];
    int n = 0, total = 0;
    uint32_t t0 = esphome::millis();
    while (esphome::millis() - t0 < 500) {
      uint8_t b;
      if (uart_read_bytes(UART, &b, 1, pdMS_TO_TICKS(5) + 1) != 1) continue;
      total++;
      if (n < 160) text[n++] = (b >= 32 && b < 127) ? (char) b : '.';
    }
    text[n] = 0;
    gpio_set_level(boot, 1);
    ESP_LOGW(TAG, "probe %s reset=%s boot=%s: %d bytes: %s", c < 3 ? "as-wired" : "swapped", reset ? "pulse" : "none",
             download ? "low" : "high", total, text);
  }
  uart_set_baudrate(UART, baud);
}

static bool enter_rom() {
  for (int attempt = 0; attempt < 3; attempt++) {
    reset_rom();
    std::vector<uint8_t> body = {0x07, 0x07, 0x12, 0x20};
    body.insert(body.end(), 32, 0x55);
    for (int i = 0; i < 5; i++) {
      std::vector<uint8_t> d;
      if (command(0x08, body, 0, d, 0, 150)) {
        wait_ms(100);
        flush();
        std::vector<uint8_t> attach(8, 0), params;
        for (uint32_t x : {0u, 0x400000u, 0x10000u, 0x1000u, 0x100u, 0xFFFFu}) put32(params, x);
        return simple(0x0D, attach) && simple(0x0B, params);
      }
    }
  }
  probe();
  return false;
}
static bool md5(uint32_t addr, uint32_t size, char out[33]) {
  std::vector<uint8_t> body, d;
  put32(body, addr);
  put32(body, size);
  put32(body, 0);
  put32(body, 0);
  if (!command(0x13, body, 0, d, 32, 10000)) return false;
  memcpy(out, d.data(), 32);
  out[32] = 0;
  return true;
}
static bool flash_begin(uint32_t addr, uint32_t size, uint32_t blocks) {
  std::vector<uint8_t> body;
  put32(body, size);
  put32(body, blocks);
  put32(body, 0x400);
  put32(body, addr);
  put32(body, 0);  // not encrypted (C6 ROM takes a fifth word)
  return simple(0x02, body, 30000);
}
// `img` is zlib-compressed (`zlen` bytes); the ROM unpacks it to `len` bytes at `addr`.
static bool write_region(const char *name, uint32_t addr, const uint8_t *img, uint32_t zlen, uint32_t len,
                         const char *want) {
  char s[64];
  snprintf(s, sizeof(s), "writing %s (%u bytes)", name, (unsigned) len);
  say(s);
  uint32_t blocks = (zlen + 0x3FF) / 0x400;
  std::vector<uint8_t> begin;  // FLASH_DEFL_BEGIN
  const uint32_t args[5] = {(len + 0x3FF) / 0x400 * 0x400, blocks, 0x400, addr, 0};
  for (uint32_t x : args) put32(begin, x);
  if (!simple(0x10, begin, 30000)) return false;
  for (uint32_t i = 0; i < blocks; i++) {
    std::vector<uint8_t> body, d;
    uint32_t n = zlen - i * 0x400 < 0x400 ? zlen - i * 0x400 : 0x400;
    put32(body, n);
    put32(body, i);
    put32(body, 0);
    put32(body, 0);
    uint8_t ck = 0xEF;
    for (uint32_t k = 0; k < n; k++) {
      uint8_t b = img[i * 0x400 + k];
      body.push_back(b);
      ck ^= b;
    }
    if (!command(0x11, body, ck, d, 0, 10000)) return false;
    progress = (i + 1) * 100 / blocks;
  }
  char got[33];
  if (!md5(addr, len, got)) return false;
  if (strcasecmp(got, want) != 0) {
    ESP_LOGW(TAG, "%s: MD5 %s, expected %s", name, got, want);
    return false;
  }
  return true;
}

// Look at Z's flash through the ROM and write what differs. Returns nullptr when Z should now boot our image
// (`same` tells whether it already held it), else why not. Never erases a Z that is not blank unless `provision`.
static const char *rom_update(bool provision, bool &same) {
  same = false;
  say("entering Z's ROM");
  if (!enter_rom()) return "no ROM sync";
  char table[33], app[33];
  if (!md5(Z_TABLE_OFF, 4096, table)) return "cannot read Z flash";
  bool ours = strcasecmp(table, Z_TABLE_MD5) == 0, blank = strcasecmp(table, Z_BLANK_MD5) == 0;
  if (blank) {  // read twice before anything that leads to an erase
    char again[33];
    blank = md5(Z_TABLE_OFF, 4096, again) && strcasecmp(again, Z_BLANK_MD5) == 0;
  }
  if (provision || blank) {
    say("provisioning Z");
    if (!write_region("bootloader", Z_BOOT_OFF, Z_BOOT, sizeof(Z_BOOT), Z_BOOT_LEN, Z_BOOT_MD5) ||
        !write_region("table", Z_TABLE_OFF, Z_TABLE, sizeof(Z_TABLE), Z_TABLE_LEN, Z_TABLE_MD5)) return "write failed";
    say("erasing Z storage");
    if (!flash_begin(0x9000, 0x20000 - 0x9000, 0)) return "erase failed";
    if (!write_region("app", Z_APP_OFF, Z_APP, sizeof(Z_APP), Z_APP_LEN, Z_APP_MD5)) return "write failed";
    return nullptr;
  }
  if (!ours) return "Z has another layout, press Provision Z";
  if (!md5(Z_APP_OFF, Z_APP_LEN, app)) return "cannot read Z flash";
  if (strcasecmp(app, Z_APP_MD5) == 0) {
    same = true;
    return nullptr;
  }
  if (!write_region("app", Z_APP_OFF, Z_APP, sizeof(Z_APP), Z_APP_LEN, Z_APP_MD5)) return "write failed";
  return nullptr;
}
}  // namespace zwf
