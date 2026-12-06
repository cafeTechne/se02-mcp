# How the SE-02's SysEx was mapped

A log of what was tested on a real SE-02 (firmware 1.10, Linux, USB) and how. The resulting map is in
`src/se02_mcp/memory.py`. Roland's manuals (Owner's Manual, MIDI Implementation Chart, v1.10 Additional Functions)
are free downloads from roland.com; `tools/manual_text.py` turns them into column-ordered text for an LLM.

## From the manuals

- Monophonic, 3 VCOs (OSC sync, cross-mod XM), filter with its own envelope, LFO, delay; 16-step sequencer with
  patterns and songs (chains), glide; preset banks A-C (D from v1.10) and a USER bank.
- MIDI IN / OUT (5-pin), Micro USB (MIDI; Roland driver on Windows / macOS, class compliant on Linux).
- MIDI chart: program change and bank select received; System Exclusive transmitted and received (format not
  published); clock received / transmitted. Received: notes, pitch bend, channel aftertouch, CC1 / 7 / 64, start /
  continue / stop.
- Jacks: TRIGGER IN / OUT, CV, GATE, VCF CV inputs, EXT INPUT (audio into the filter / delay), OUTPUT, PHONES.

## Identity and Roland RQ1 / DT1

- Identity reply: `F0 7E 10 06 02 41 44 03 00 00 00 03 00 00 F7` (Roland 41h, device ID 10h, family 44 03).
- RQ1 with model ID `00 00 00 44` (`F0 41 10 00 00 00 44 11 aa aa aa aa ss ss ss ss cs F7`) answers with DT1 for
  areas `00`, `02`, `05`, `06`, `10`, `20` (and stored `11`, `21`); 01, 03, 04, 08, 30, 40 gave no reply.

## Watch sessions

`tools/watch.py` polls every area and prints each byte that changes, with the CCs sent at the same moment, while one
control at a time is moved:

- 05 = current patch (240 bytes, nibble pairs 0-255, name at 208); 10 = current pattern (16-byte header + 16 steps x
  8); 20 = current song (16-byte header + 16 parts x 8); 00 / 02 = system.
- Knobs also send CCs (when CC Out includes USB); CC116 / CC117 = PWM LFO rate / depth (not in Roland's chart).
  OSC 2 / 3 TUNE = CC27 / CC28 (the chart calls them "OSC FINE 1 / 2"), patch offsets 58 / 60.
- Values are 8-bit in SysEx (0-255): finer than the CCs.
- Tempo = 3 nibbles, BPM x 10 (pattern and song bytes 0-2). Sync is per pattern (header byte 12: Int / MIDI / USB /
  Trigger), so each pattern that should follow an external clock needs MIDI.
- Steps: on, note, gate, glide, PRM on, PRM parameter ((patch offset - 60) / 2: cutoff 25, emphasis 28), PRM value
  (nibble pair).
- Song part: pattern (nibble pair, as displayed), bank, patch - 1, repeats - 1.
- Switch positions: each switch moved through its positions while the panel label was read. Surprises: XMOD TO MW
  0-2 = C, B, A; NORM/INVERT 0 = INVERT; REL has 3 positions (OFF, "1,2", "2"); LFO/GATE 0 = GATE; LFO MODE 0-2 =
  FREE, KEY, 1X; LFO SYNC 0-3 = off, L, D, LD; glide TYPE 0-2 = OFF, EXP, LIN; RANGE 0-5 = LO, 32' ... 2'.
  Unlabelled on/off switches: 0 off / 1 on (they send CC 0 / 127); the manual doesn't say which way is on.

## Writes

- DT1 into the edit buffers works (read back exact) and is heard at once.
- DT1 into the stored areas (06 nn patches, 11 nn patterns, 21 nn songs; nn = 0-based number) persists through a
  power cycle: no Write on the unit needed.
- System (area 00): MIDI Ch, CC Out, PC Out, MIDI Thru, Chain, Saver, MIDI Key Trigger, Auto Off, Sync at bytes
  0-8; CV fine tune / key follow at 10 / 12. The system setup screen (hold [EXIT] at power-on) doesn't answer RQ1, and
  each [VALUE] push saves and exits; the bytes were identified by writing probes over USB and reading the values on
  the display.

## Display probes

Test values written to the edit buffers and read on the display (everything restored afterwards, stored memories
compared unchanged against a full backup):

- Gate: byte 0-99 shows 1-100 (%; the knob's floor is 10), 100 = tie (set on the panel, read back).
- Direction 0-3 = forward, backward, pendulum, random (PERFORM [9]-[12] lit); destination 0-2 = Int, Ext (shows
  "E=t"), bot; key trigger 0-2 = OFF, On, trn. Song destination / key trigger use the same values (set on the panel,
  read back).
- Patch bank in songs and patterns: 1 A, 2 B, 3 C, 4 USER, 5 D (set on the panel, read back; a pattern header follows
  program changes the same way). In song PATCH view the selected bank's button blinks, so a blinking [A] there is not
  bank D. Over MIDI, bank select CC0 4 = D (patch mode showed the blinking [A] of bank D).
- MIDI Ch 17 = ONn (omni: a program change on channel 9 was obeyed).
- Clear (v1.10): pattern = all steps off, C4, gate 50 %, tempo 88, 1/16, steps 1-16, forward; song = no parts (part
  bank byte 5), tempo 88; patch = default sound with an empty name (factory blank user patches are named
  "----------------"). The panel clear only clears what is loaded.
- Edit-buffer writes to the song are lost when the unit reloads the song ([EXIT], mode switch): read the display right
  after writing.
- Program change selects a sound, never a pattern, even in sequencer mode; no MIDI message selects a pattern.

## Auto-tune (PITCH CALIBRATION) is panel-only

Owner's manual: mode switch to PATCH, hold [TRANSPOSE] + push [VALUE], "Start tuning ?", push [VALUE] again. Watched
over USB while it ran: the only traffic was the mode switch (CC43 127, which loads the patch); the calibration sent no
MIDI and changed no readable area. `se02_tune` returns the panel steps.

## USB and the keys

With USB connected, a K-25m keyboard on the SE-02 felt sluggish on every patch (no program had the port open);
unplugging USB fixed it. Use USB for programming sessions, unplug it to play.

## Not mapped

- System area 02 (no setup page changed it).
- Song loop byte and pattern header bytes 6, 14, 15 are read and written as found, not probed on the display.
- Panel-only: master TUNE (not stored in patches, no CC), PLAY / OCT / COMP / MANUAL, realtime record and step-note
  entry, factory reset, USB drive backup ([2] held at power-on) / restore ([3]), pitch calibration.
