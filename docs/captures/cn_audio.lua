-- Wireshark dissector for our audio (UDP 5004) and feedback (UDP 5005) packets.
-- Use it with:  wireshark -X lua_script:docs/captures/cn_audio.lua FILE.pcap
-- Layouts: common/packet.py and control/feedback.py.

local fb = Proto("cnfeedback", "CN feedback report")
local ff = {
  version = ProtoField.uint8("cnfeedback.version", "Version", base.DEC, nil, 0xF0),
  type    = ProtoField.uint8("cnfeedback.type", "Type", base.DEC, {[3] = "feedback"}, 0x0F),
  seq     = ProtoField.uint32("cnfeedback.highest_seq", "Highest sequence number"),
  loss    = ProtoField.uint16("cnfeedback.loss", "Loss (per mille)"),
  late    = ProtoField.uint16("cnfeedback.late", "Late packets (per mille)"),
  jitter  = ProtoField.uint16("cnfeedback.jitter", "Jitter (ms)"),
  buffer  = ProtoField.uint16("cnfeedback.buffer", "Buffer (ms)"),
}
fb.fields = ff

function fb.dissector(buf, pinfo, tree)
  if buf:len() ~= 13 then return 0 end
  pinfo.cols.protocol = "FEEDBACK"
  pinfo.cols.info = string.format("highest=%d loss=%d late=%d jitter=%d buffer=%d",
    buf(1, 4):uint(), buf(5, 2):uint(), buf(7, 2):uint(), buf(9, 2):uint(), buf(11, 2):uint())
  local t = tree:add(fb, buf(0, 13))
  t:add(ff.version, buf(0, 1)); t:add(ff.type, buf(0, 1)); t:add(ff.seq, buf(1, 4))
  t:add(ff.loss, buf(5, 2)); t:add(ff.late, buf(7, 2))
  t:add(ff.jitter, buf(9, 2)); t:add(ff.buffer, buf(11, 2))
end

local audio = Proto("cnaudio", "CN audio packet")
local af = {
  version = ProtoField.uint8("cnaudio.version", "Version", base.DEC, nil, 0xF0),
  type    = ProtoField.uint8("cnaudio.type", "Type", base.DEC, {[1] = "audio", [2] = "parity"}, 0x0F),
  codec   = ProtoField.uint8("cnaudio.codec", "Codec", base.DEC, {[0] = "PCM", [1] = "Opus"}),
  seq     = ProtoField.uint32("cnaudio.seq", "Sequence number"),
  ts      = ProtoField.uint32("cnaudio.timestamp", "Timestamp (samples)"),
  len     = ProtoField.uint16("cnaudio.length", "Payload length (bytes)"),
}
audio.fields = af

function audio.dissector(buf, pinfo, tree)
  -- Feedback leaves from the receiver's audio port, so Wireshark may try this dissector first.
  if pinfo.src_port == 5004 then return fb.dissector(buf, pinfo, tree) end
  if buf:len() < 12 then return 0 end
  pinfo.cols.protocol = "AUDIO"
  pinfo.cols.info = string.format("seq=%d ts=%d len=%d",
    buf(2, 4):uint(), buf(6, 4):uint(), buf(10, 2):uint())
  local t = tree:add(audio, buf(0, 12))
  t:add(af.version, buf(0, 1)); t:add(af.type, buf(0, 1)); t:add(af.codec, buf(1, 1))
  t:add(af.seq, buf(2, 4)); t:add(af.ts, buf(6, 4)); t:add(af.len, buf(10, 2))
end

local udp = DissectorTable.get("udp.port")
udp:add(5004, audio)
udp:add(5005, fb)
