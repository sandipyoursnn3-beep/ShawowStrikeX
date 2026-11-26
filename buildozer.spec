[app]
title = Shadow Strike
package.name = shadowstrike
package.domain = com.sandipgames
source.dir = .
source.include_exts = py,png,jpg,jpeg,webp,bmp,json,wav,ogg,mp3,txt
version = 1.0.0
requirements = python3,pygame,plyer
orientation = landscape
fullscreen = 1
android.api = 33
android.minapi = 23
android.ndk = 25b
android.archs = arm64-v8a
android.permissions = READ_MEDIA_IMAGES,READ_EXTERNAL_STORAGE
p4a.bootstrap = sdl2

[buildozer]
log_level = 2
warn_on_root = 1
