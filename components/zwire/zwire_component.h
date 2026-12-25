#pragma once
#include <cstdint>
#include <string>
#include "esphome/core/component.h"
#include "zwire_link.h"
#include "zwire_z_blob.h"
#include "zwire_flasher.h"
#include "zwire_w.h"

namespace esphome {
namespace zwire {

class ZwireComponent : public Component {
 public:
  void set_peers(const std::string &peers) { this->peers_ = peers; }
  void set_link_key(const std::string &key) { this->link_key_ = key; }
  void set_lqi(int lqi) { this->lqi_ = lqi; }
  void set_auto_flash(bool v) { this->auto_flash_ = v; }
  void set_auto_provision(bool v) { this->auto_provision_ = v; }
  void set_auto_enable(bool v) { this->auto_enable_ = v; }
  void set_split_channel(uint8_t ch) { this->split_channel_ = ch; }
  void set_prefer_rssi(uint8_t abs_dbm) { this->prefer_rssi_ = abs_dbm; }
  void set_drop_peer_radio(bool v) { this->drop_peer_radio_ = v; }

  float get_setup_priority() const override { return setup_priority::AFTER_WIFI; }

  void setup() override {
    zww::g_autoflash = this->auto_flash_;
    zww::g_auto_provision = this->auto_provision_;
    zww::g_auto_enable = this->auto_enable_;
    zww::g_default_split = this->split_channel_;
    zww::g_default_prefer_rssi = this->prefer_rssi_;
    zww::g_default_drop_peer = this->drop_peer_radio_;
    zww::start(this->peers_.c_str(), this->link_key_.c_str(), this->lqi_);
  }

 protected:
  std::string peers_;
  std::string link_key_;
  int lqi_{60};
  bool auto_flash_{true};
  bool auto_provision_{true};
  bool auto_enable_{false};
  uint8_t split_channel_{0};
  uint8_t prefer_rssi_{0};
  bool drop_peer_radio_{false};
};

}  // namespace zwire
}  // namespace esphome
