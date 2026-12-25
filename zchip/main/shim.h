// Z's radio shim: the single-chip shim (apps/zwire/esphome/zwire_shim.cpp, v19) with the data link to W in place of the
// UDP link. Z owns the three switches (wire, deaf, isolate) and the counters that describe the radio side.
#pragma once
#include <cstddef>
#include <cstdint>
#include "zwire_link.h"

typedef void (*shim_send_t)(uint8_t type, uint16_t seq, const void *payload, size_t len);  // to W

void shim_init(shim_send_t send, int d1_gpio);
void shim_set_peers(const zl::PeerEntry *peers, uint8_t count);  // from W's PEER message
void shim_wire_in(uint8_t lqi, const uint8_t *psdu, uint8_t len);
void shim_tx_done(uint16_t seq, uint8_t result);
void shim_tick();  // applies the kill-switch rule: D1 low or no PEER for 6 s clears the three switches
void shim_set_enabled(bool on);
void shim_set_deaf(bool on);
void shim_set_isolate(bool on);
bool shim_enabled();
bool shim_deaf();
bool shim_isolate();
bool shim_link_up();
void shim_ping();                  // ZDO IEEE-address request to the other unit
void shim_ping_addr(uint16_t dst);  // the same to any short address (shell "ping0": the coordinator)
void shim_set_split(uint8_t channel);  // 0 = off; 11..26: see shim.cpp
uint8_t shim_split();
uint8_t shim_split_active();
void shim_set_prefer_rssi(uint8_t abs_dbm);  // 0 = off; 30..100 => drop radio control frames with RSSI < -abs_dbm
uint8_t shim_prefer_rssi();
void shim_set_drop_peer(bool on);  // auto-drop radio frames from active Zwire peers while wire is up
bool shim_drop_peer();
void shim_set_trace(bool on);  // shell: print each frame to or from this unit or the coordinator
void shim_reset_counters();
void shim_reset_hear();
void shim_stats(uint32_t *out);  // N_STATS values, only the ones Z owns are meaningful
void shim_kids(char *buf, size_t sz);
void shim_hear(char *buf, size_t sz);
