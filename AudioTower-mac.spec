from PyInstaller.utils.hooks import collect_all

datas, binaries, hidden = collect_all('_sounddevice_data')
datas += [('assets/audio-tower.ico', 'assets'), ('assets/fonts/*.otf', 'assets/fonts'),
          ('assets/icons/*.svg', 'assets/icons'), ('LICENSE', '.'),
          ('THIRD_PARTY_NOTICES.md', '.'), ('licenses', 'licenses')]
binaries.append(('audio_tower/tune/libta_tune.dylib', 'tune'))
binaries.append(('audio_tower/platforms/macos/libat_audio.dylib', 'tune'))
a = Analysis(['audio_tower/__main__.py'], pathex=[SPECPATH],
             binaries=binaries, datas=datas, hiddenimports=hidden + ['_cffi_backend'],
             excludes=['audio_tower.platforms.windows', 'numpy', 'tkinter', '_tkinter'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='AudioTower', console=False)
coll = COLLECT(exe, a.binaries, a.datas, name='AudioTower-mac')
app = BUNDLE(coll, name='Audio Tower.app', icon='build/AudioTower.icns',
             bundle_identifier='dev.shannonlee.audio-tower',
             info_plist={'NSMicrophoneUsageDescription': '목소리를 녹음하고 선택한 장치로 들려주기 위해 마이크를 사용합니다.',
                         'NSAudioCaptureUsageDescription': '다른 앱이 내는 소리를 MR로 녹음하고, Chrome 소리를 가상 마이크로 보내고, 앱별 음량을 바꾸기 위해 시스템 오디오를 사용합니다.'})
