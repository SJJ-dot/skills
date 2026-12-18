# WiOTA Network Alignment & Transparent-Channel Troubleshooting

## Init sequence (both ends; effectively identical)

```
uc_wiota_static_data_init()  // must be first
uc_wiota_log_switch(0,0)
uc_wiota_init()
uc_wiota_get_system_config(&config)  // only subsystemid changed in code
config.subsystemid = 0x5A5A5A5A
uc_wiota_set_userid(&id_from_module_id, 4)
uc_wiota_set_freq_info(137)          // fallback 10 on failure
uc_wiota_set_system_config(&config)
uc_wiota_set_crc(1)
uc_wiota_set_data_rate(0, 3)         // MCS3
uc_wiota_set_detect_time(0)
uc_wiota_set_unisend_fail_cnt(2)
uc_wiota_set_subframe_num(4)
uc_wiota_set_cur_power(107)          // auto power; earlier 21 is overridden
uc_wiota_run()
uc_wiota_register_recv_data_callback(cb, UC_CALLBACK_NORAMAL_MSG)
// slave only: ucm_proto_init(); 100ms ucm_proto_poll()
```

Master does this in `relay_wiota_start()` (`04_relay/relay.c:387-413`); slave in the WiOTA task (`PS/app/test/test_wiota_send_data.c:104-165`). Master has `relay_init()` from `main()`; slave has `wiota_async_data_recv_and_send_demo()`.

## Explicit network parameters (identical on both ends)

| Parameter | Value |
|---|---|
| subsystemid | `0x5A5A5A5A` |
| freq_idx | `137` (fallback `10`) |
| crc | `1` |
| data_rate | `(0,3)` MCS3 |
| detect_time | `0` |
| unisend_fail_cnt | `2` (unicast only) |
| subframe_num | `4` |
| cur_power | `107` (auto) |
| userid | last 4 bytes of module ID, big-endian |

**No LoRaWAN-style join/nid/class API exists.** Network isolation = subsystemid + freq; host role is an application-layer convention.

## Static parameters from Flash (the real mismatch trap)

Code reads these via `get_system_config()` but never sets them explicitly — they come from each board's static/Flash config, so two boards with different flashing/AT history can diverge and lose physical-layer sync:

| Parameter | Required |
|---|---|
| symbol_length | `1` (256) |
| bandwidth | `1` (200 kHz) |
| spectrum_idx | `3` (470~510 MHz) |
| pz | `8` |
| btvalue | `1` |
| pp | static-defined, not modified |

`wiota_app.c:65-74` documents a past failure where runtime `set_system_config` conflicted with later config and desynced master/slave symbol/bandwidth. AT quick-connect (`quick_connect.c:205-245`) can also rewrite these static values.

Also: `freq_idx` 137 requested but SDK reads back **160** on real hardware (README.md). Compare the **read-back** value on both boards, not the constant.

## Addresses, binding, payload

- Module ID → user id: take ASCII hex string, convert pairs to bytes, take last 4 bytes big-endian (`RBIGU4(&hex[len-4])`).
- `addr` (1..N) exists only in APP for display, never on air.
- Frame: `0xAA | ver(0x01) | cmd | src[4] | dst[4] | seq | len | data[len] | crc16[2]`, big-endian, CRC-16/CCITT-FALSE (init 0xFFFF, poly 0x1021, "123456789"→0x29B1).
- Master downlink: stamps `src` = its own WiOTA id, maps `dst==0xFFFFFFFF` → WiOTA `userId=0` (broadcast), else `userId=dst` (unicast), then `uc_wiota_send_data(userId, frame, len, ..., 60000, ...)`.
- Slave uplink: `userId = s_master_id`, learned at runtime from the `src` of any valid downlink; before learning uses broadcast. `UCM_POLL_ONLY=1` → only answers **unicast** `0x14`; broadcast `0x14` is ignored (`cmd.c:477-495`). `0x13` bind-ack is the only unsolicited frame it emits.
- Binding: APP broadcasts `0x12` (`data={0x01}`, dst broadcast) → master relays and stamps src → each slave delays 0.5~1.2 s and returns `0x13` (src = its id). APP collects ids in a 10 s window, persists them; no rebinding after power cycle unless module id changes or APP store is cleared. Master does not participate in binding.
- `0x01` payload length is 17 bytes with `UCM_LINK_MONITOR=1` (total frame 32 bytes) — parse by `len`, not fixed 10/15 bytes.

## Transparent-channel 7-step checklist

Applies when two modules run identical firmware derived from master `relay.c` and do not communicate.

1. **No traffic at all (most likely).** relay firmware only sends on wireless when a valid serial frame arrives; its own `0x20`/`0x31` go to serial only. Two modules, no host feeding frames → radio idle. Check `relay_stat` counters; inject a broadcast frame on A's serial and see whether B's serial emits it.
2. **Flash static PHY mismatch.** Compare the 6 static parameters above on both boards; reconfigure identically via AT and power-cycle.
3. **freq_idx read-back mismatch.** Compare `uc_wiota_get_freq_info()` actual values (137 vs 160 issue).
4. **Not byte-transparent.** `relay_frame_check()` validates head/version/length/CRC16; malformed injected data is discarded before radio.
5. **Addressing.** `userid` = module ID last 4 bytes; ensure the two ids differ (no hardcoded id). Broadcast `dst=0xFFFFFFFF` → userId 0; unicast uses peer id, big-endian.
6. **src stamping.** Relayed frames get `src` overwritten with sender's id; peer's host must extract it and put it in `dst` for unicast reply.
7. **Cold boot POR.** If a board only works after pressing reset, capture cold-boot UART (COM7, 115200 8N1) and check hardware power/reset circuit.

## Diagnostics

- Master MSH `relay_stat` — print counters / my_id.
- Slave MSH `ucm_stat` — print `my/master/tx/rx/bad/filtered`.
- Slave serial `忽略广播点名（严格轮询）` means a broadcast `0x14` was correctly ignored.
- Android logcat filters: `▶Link POLL`, `▶Link RTT`, `▶Link NO_RESPONSE`, `▶Link HEART`, `▶Link QOS`, `▶Link LOSS`.

## Offline statistics semantics (APP)

When a device is offline/stale, UI must report no-data rather than frozen values: frame rate `0`, RSSI/SNR `~`, loss/RTT `--`, 收/发帧 `0 / appTxCount` (APP actually sent queries keep incrementing). `totalUplinkFrames` freezes (no RX) while `pollRounds` keeps increasing (APP still polling).
