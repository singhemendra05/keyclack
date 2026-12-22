CUSTOM SOUND PACKS
==================

Put each pack in its own folder here, e.g. packs\MyKeyboard\
Restart KeyClack (or click "Open packs folder") to see new packs.

Option 1: a Mechvibes sound pack
--------------------------------
Any Mechvibes pack that uses ONE sound file works: a folder with
config.json and its .ogg/.wav file. Both the old (v1) and new (v2)
Mechvibes formats are supported. Check each pack's license before you
share it.

Option 2: your own recordings (.wav)
------------------------------------
  normal_press.wav      (required)  any normal key going down
  normal_release.wav                any normal key coming up
  space_press.wav / space_release.wav
  enter_press.wav / enter_release.wav
  large_press.wav / large_release.wav   (Backspace, Shift, Tab, Caps Lock)

Missing files fall back to the normal_ sound. A missing release is silent.
Several takes add variety: normal_press_1.wav, normal_press_2.wav, ...

Recording tips: one key press per file, trimmed tight, under 0.2 s,
quiet room, 16/24-bit PCM .wav.

The packs folder is NOT uploaded to GitHub (see .gitignore), so sounds
you don't have the rights to share stay on your PC.
