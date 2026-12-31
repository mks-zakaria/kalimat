# Rules for the release build (R8). Each library ships its own rules; add app rules here.

# The ad SDK brings in WorkManager, whose Room database is created by reflection.
# Without its constructor the release build crashes at launch.
-keep class * extends androidx.room.RoomDatabase { <init>(); }
