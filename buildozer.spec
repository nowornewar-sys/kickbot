[app]
title          = Kick Viewer Bot
package.name   = kickviewerbot
package.domain = com.redlue
source.dir     = .
source.include_exts = py,png,jpg,kv,atlas,json,txt
version        = 3.0.0

requirements = python3==3.11.6,kivy==2.3.0,kivymd==1.2.0,websockets==12.0,curl-cffi==0.6.2,certifi,charset-normalizer,idna,urllib3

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
