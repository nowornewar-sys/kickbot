[app]
title          = Kick Viewer Bot
package.name   = kickviewerbot
package.domain = com.redlue
source.dir     = .
source.include_exts = py,png,jpg,kv,atlas,json,txt
version        = 3.0.0

requirements = python3==3.11.18,kivy==2.3.0,kivymd==1.2.0,websockets==12.0,httpx==0.27.0,certifi,charset-normalizer,idna,urllib3,anyio,sniffio,h11,httpcore

android.minapi        = 21
android.ndk           = 25b
android.sdk           = 33
android.build_tools   = 33.0.0
android.accept_sdk_license = True
android.permissions   = INTERNET,ACCESS_NETWORK_STATE
android.archs         = arm64-v8a
android.orientation   = portrait
fullscreen            = 0

[buildozer]
log_level = 2
warn_on_root = 1
