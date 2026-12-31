// Zwire two-chip data link (D6/D7), shared by Z (apps/zwire/zchip) and W (zwire_w.h). DEV-908, design section 5.
// Frame on the wire: COBS( type u8 | seq u16 | len u16 | payload | crc16 ) 0x00. Little-endian. CRC16-CCITT.
#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace zl {
constexpr int DATA_BAUD = 921600;   // D6/D7
constexpr int DIAG_BAUD = 460800;   // D8/D9
constexpr size_t MAX_PAYLOAD = 800;
constexpr size_t MAX_RAW = 5 + MAX_PAYLOAD + 2;
constexpr size_t MAX_WIRE = MAX_RAW + MAX_RAW / 254 + 3;  // COBS overhead, leading and trailing 0x00

enum Type : uint8_t { HELLO = 1, WIRE_OUT, WIRE_IN, TX_DONE, PEER, CTRL, STATS, PING, PONG, HELLO_REQ };

// Hello.flags
constexpr uint8_t F_ENABLE = 1, F_DEAF = 2, F_ISOLATE = 4, F_JOINED = 8, F_D1 = 16, F_ARMED = 32, F_LINK = 64,
                  F_SPLIT = 128;
// WIRE_OUT payload: flags u8, psdu
constexpr uint8_t O_AR = 1, O_BCAST = 2;
// TX_DONE payload: result u8 (0 acknowledged by the other unit, 1 not)
// PEER payload: count u8, followed by count x PeerEntry (live peers only; 0 = no peer up)
constexpr int MAX_PEERS = 8;
constexpr uint8_t PF_HOUSE = 1;  // peer is on the house Zigbee channel (not in channel-split mode)
struct __attribute__((packed)) PeerEntry {
  uint16_t short_addr;
  uint8_t flags;
};
// WIRE_IN payload: lqi u8, psdu
// CTRL payload: op u8, arg u8
enum Op : uint8_t {
  OP_ENABLE = 1, OP_DEAF, OP_ISOLATE, OP_PING_PEER, OP_RESET_COUNTERS, OP_RESET_HEAR, OP_REBOOT, OP_FACTORY_RESET,
  OP_ARM, OP_ALL_OFF, OP_SPLIT, OP_PREFER_RSSI, OP_DROP_PEER
};

struct __attribute__((packed)) Hello {
  char app_id[16];
  uint8_t reset_reason;
  uint32_t uptime_s, boots;
  uint16_t short_addr;
  uint8_t channel, flags;
  uint8_t ieee[8];
  uint32_t crc_errors;
};

// STATS payload: N_STATS u32 counters, then the "kids" string and the "hear" string, each NUL-terminated.
constexpr int N_STATS = 64;
// Counters Z owns; every other index is W's. See zwire_w.h for the meaning of each number.
inline bool z_owns(int i) { return i == 5 || (i >= 8 && i <= 15) || i == 24 || i >= 45; }

inline uint16_t crc16(const uint8_t *p, size_t n) {
  uint16_t c = 0xFFFF;
  while (n--) {
    c ^= (uint16_t) (*p++) << 8;
    for (int i = 0; i < 8; i++) c = (c & 0x8000) ? (c << 1) ^ 0x1021 : c << 1;
  }
  return c;
}

// Builds one wire frame into `out` (at least MAX_WIRE bytes). Returns its length, 0 if the payload is too long.
inline size_t encode(uint8_t type, uint16_t seq, const void *payload, size_t len, uint8_t *out) {
  if (len > MAX_PAYLOAD) return 0;
  uint8_t raw[MAX_RAW];
  raw[0] = type;
  raw[1] = seq & 0xFF;
  raw[2] = seq >> 8;
  raw[3] = len & 0xFF;
  raw[4] = len >> 8;
  if (len) memcpy(raw + 5, payload, len);
  uint16_t c = crc16(raw, 5 + len);
  raw[5 + len] = c & 0xFF;
  raw[6 + len] = c >> 8;
  size_t n = 7 + len, o = 0;
  out[o++] = 0;  // ends whatever noise came before (Z's ROM prints on this wire at every reset)
  size_t code_at = o++;
  uint8_t code = 1;
  for (size_t i = 0; i < n; i++) {
    if (raw[i] != 0) {
      out[o++] = raw[i];
      code++;
    }
    if (raw[i] == 0 || code == 0xFF) {
      out[code_at] = code;
      code_at = o++;
      code = 1;
    }
  }
  out[code_at] = code;
  out[o++] = 0;
  return o;
}

struct Decoder {
  uint8_t enc[MAX_WIRE];
  uint8_t raw[MAX_WIRE];
  size_t n = 0;
  bool overflow = false;
  uint32_t errors = 0;  // chunks between two 0x00 that were not a valid frame
  uint8_t type = 0;
  uint16_t seq = 0, len = 0;
  const uint8_t *payload() const { return raw + 5; }

  // Returns true when `b` completes a valid frame (type, seq, len, payload() are then set until the next call).
  bool feed(uint8_t b) {
    if (b != 0) {
      if (n < sizeof(enc)) enc[n++] = b;
      else overflow = true;
      return false;
    }
    size_t used = n;
    bool over = overflow;
    n = 0;
    overflow = false;
    if (used == 0) return false;
    size_t o = 0, i = 0;
    bool bad = over;
    while (!bad && i < used) {
      uint8_t code = enc[i++];
      if (i + code - 1 > used) {
        bad = true;
        break;
      }
      for (uint8_t k = 1; k < code; k++) raw[o++] = enc[i++];
      if (code < 0xFF && i < used) raw[o++] = 0;
    }
    if (!bad && o >= 7) {
      len = raw[3] | (raw[4] << 8);
      if (o == (size_t) 7 + len && crc16(raw, 5 + len) == (uint16_t) (raw[5 + len] | (raw[6 + len] << 8))) {
        type = raw[0];
        seq = raw[1] | (raw[2] << 8);
        return true;
      }
    }
    errors++;
    return false;
  }
};
}  // namespace zl
