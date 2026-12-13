package com.smartcare.app.services

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.os.Build
import android.os.IBinder
import android.os.Looper
import com.google.android.gms.location.FusedLocationProviderClient
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import com.smartcare.app.core.ApiClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import org.json.JSONObject

/**
 * Foreground GPS service using Android Fused Location Provider for real ambulance location updates.
 * Labels transmissions with gps_source = "real_android_gps" to distinguish from SIMULATED DEMO GPS.
 */
class LocationTrackingService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private lateinit var fusedClient: FusedLocationProviderClient
    private var ambulanceId: String = "amb-1"

    private val callback = object : LocationCallback() {
        override fun onLocationResult(result: LocationResult) {
            val loc = result.lastLocation ?: return
            scope.launch {
                try {
                    ApiClient.put(
                        "/ambulance/$ambulanceId/location",
                        JSONObject().apply {
                            put("lat", loc.latitude)
                            put("lng", loc.longitude)
                            put("speed_kmh", if (loc.hasSpeed()) loc.speed * 3.6 else 0.0)
                            put("heading_deg", if (loc.hasBearing()) loc.bearing.toInt() else 0)
                            put("gps_source", "real_android_gps")
                        }
                    )
                } catch (_: Exception) {
                    // Network errors retried on next interval
                }
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        fusedClient = LocationServices.getFusedLocationProviderClient(this)
    }

    @SuppressLint("MissingPermission")
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        ambulanceId = intent?.getStringExtra("ambulance_id") ?: "amb-1"
        startForeground(108, buildNotification())
        val req = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 5000L)
            .setMinUpdateIntervalMillis(3000L)
            .build()
        fusedClient.requestLocationUpdates(req, callback, Looper.getMainLooper())
        return START_STICKY
    }

    private fun buildNotification(): Notification {
        val channelId = "smartcare_gps"
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(channelId, "SMARTCARE Live GPS", NotificationManager.IMPORTANCE_LOW)
            getSystemService(NotificationManager::class.java).createNotificationChannel(ch)
        }
        return Notification.Builder(this, channelId)
            .setContentTitle("SMARTCARE Ambulance Tracking")
            .setContentText("Sharing verified real-time GPS location")
            .setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .build()
    }

    override fun onDestroy() {
        fusedClient.removeLocationUpdates(callback)
        scope.cancel()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
