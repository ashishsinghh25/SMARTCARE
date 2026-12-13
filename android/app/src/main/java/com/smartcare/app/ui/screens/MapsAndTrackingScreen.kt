package com.smartcare.app.ui.screens

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color as AndroidColor
import android.location.LocationManager
import android.net.Uri
import android.os.Looper
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.LocalHospital
import androidx.compose.material.icons.filled.MyLocation
import androidx.compose.material.icons.filled.Navigation
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import com.smartcare.app.core.ApiClient
import com.smartcare.app.services.LocationTrackingService
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject
import org.osmdroid.config.Configuration
import org.osmdroid.tileprovider.tilesource.TileSourceFactory
import org.osmdroid.util.GeoPoint
import org.osmdroid.views.MapView
import org.osmdroid.views.overlay.Marker
import org.osmdroid.views.overlay.Polygon
import org.osmdroid.views.overlay.Polyline
import org.osmdroid.views.overlay.TilesOverlay
import java.net.URLEncoder

private val NEUTRAL_INDIA_CENTER = GeoPoint(22.9734, 78.6569)
private const val NEUTRAL_INDIA_ZOOM = 5.0
private const val GPS_FOCUS_ZOOM = 15.0

private fun isDeviceLocationEnabled(context: Context): Boolean {
    val lm = context.getSystemService(Context.LOCATION_SERVICE) as? LocationManager ?: return false
    return lm.isProviderEnabled(LocationManager.GPS_PROVIDER) ||
        lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MapsAndTrackingScreen(
    role: String,
    onBack: () -> Unit
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val darkTheme = isSystemInDarkTheme()

    LaunchedEffect(Unit) {
        Configuration.getInstance().userAgentValue = context.packageName
    }

    // Separate live GPS state vs manual searched area — NEVER hardcode user lat/lng
    var gpsPoint by remember { mutableStateOf<GeoPoint?>(null) }
    var gpsAccuracyMeters by remember { mutableStateOf<Float?>(null) }
    var manualAreaPoint by remember { mutableStateOf<GeoPoint?>(null) }
    var locationStatus by remember { mutableStateOf("detecting") } // detecting | granted | denied | gps_disabled | error
    var radiusKm by remember { mutableStateOf(10.0) }
    var manualQuery by remember { mutableStateOf("") }
    var hasAutoCenteredOnGps by remember { mutableStateOf(false) }

    var permissionGranted by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
                ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
        )
    }

    var hospitals by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var routePoints by remember { mutableStateOf<List<GeoPoint>>(emptyList()) }
    var selectedHospital by remember { mutableStateOf<JSONObject?>(null) }
    var activeTrip by remember { mutableStateOf<JSONObject?>(null) }
    var driverSharing by remember { mutableStateOf(false) }
    var statusText by remember { mutableStateOf("Detecting your current GPS location...") }
    var mapViewRef by remember { mutableStateOf<MapView?>(null) }

    val activeOrigin: GeoPoint? = manualAreaPoint ?: gpsPoint
    val fusedClient = remember { LocationServices.getFusedLocationProviderClient(context) }

    fun fetchNearby(origin: GeoPoint? = activeOrigin, radius: Double = radiusKm, emergencyOnly: Boolean = false) {
        if (origin == null) return
        statusText = "Finding hospitals near your location..."
        scope.launch {
            try {
                val res = ApiClient.get(
                    "/maps/hospitals/nearby?lat=${origin.latitude}&lng=${origin.longitude}&radius_km=$radius&emergency_only=$emergencyOnly&include_overpass=true&include_mock=false"
                )
                val arr = res.optJSONArray("hospitals")
                val list = mutableListOf<JSONObject>()
                if (arr != null) {
                    for (i in 0 until arr.length()) list.add(arr.getJSONObject(i))
                }
                hospitals = list
                val degraded = res.optBoolean("service_degraded", false)
                statusText = when {
                    degraded && list.isEmpty() -> "Hospital search is temporarily unavailable. Please try again."
                    list.isEmpty() -> "No hospitals found in this area. Try increasing your search radius."
                    manualAreaPoint != null -> "Nearby healthcare facilities found (${list.size} within ${radius.toInt()} km of searched area — Not Live GPS)."
                    else -> "Nearby healthcare facilities found (${list.size} within ${radius.toInt()} km)."
                }
            } catch (_: Exception) {
                statusText = "Hospital search is temporarily unavailable. Please try again."
            }
        }
    }

    fun requestFreshGpsLocation(forceRecenter: Boolean = false) {
        if (!permissionGranted) {
            locationStatus = "denied"
            statusText = "Please enable location permission to find nearby hospitals."
            return
        }
        if (!isDeviceLocationEnabled(context)) {
            locationStatus = "gps_disabled"
            statusText = "GPS is disabled on this device. Enable Location Services or search manually by city/PIN."
            return
        }
        try {
            fusedClient.getCurrentLocation(Priority.PRIORITY_HIGH_ACCURACY, null)
                .addOnSuccessListener { loc ->
                    if (loc != null) {
                        val pt = GeoPoint(loc.latitude, loc.longitude)
                        gpsPoint = pt
                        gpsAccuracyMeters = if (loc.hasAccuracy()) loc.accuracy else null
                        locationStatus = "granted"
                        if (forceRecenter || (!hasAutoCenteredOnGps && manualAreaPoint == null)) {
                            manualAreaPoint = null
                            hasAutoCenteredOnGps = true
                            mapViewRef?.controller?.setZoom(GPS_FOCUS_ZOOM)
                            mapViewRef?.controller?.animateTo(pt)
                        }
                        fetchNearby(pt, radiusKm)
                    } else {
                        locationStatus = "error"
                        statusText = "Current GPS position unavailable. Retry or search manually by city/PIN."
                    }
                }
                .addOnFailureListener {
                    locationStatus = "error"
                    statusText = "Unable to retrieve GPS location: ${it.message}. Search manually below."
                }
        } catch (_: SecurityException) {
            locationStatus = "denied"
            statusText = "Please enable location permission to find nearby hospitals."
        }
    }

    val permLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { res ->
        permissionGranted = res[Manifest.permission.ACCESS_FINE_LOCATION] == true ||
            res[Manifest.permission.ACCESS_COARSE_LOCATION] == true
        if (permissionGranted) {
            requestFreshGpsLocation(forceRecenter = true)
        } else {
            locationStatus = "denied"
            statusText = "Please enable location permission to find nearby hospitals."
        }
    }

    // Request permission & detect GPS automatically on screen open
    LaunchedEffect(Unit) {
        if (permissionGranted) {
            requestFreshGpsLocation(forceRecenter = true)
        } else {
            permLauncher.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
        }
    }

    // Live movement updates with throttling + explicit cleanup on dispose
    DisposableEffect(permissionGranted) {
        var callback: LocationCallback? = null
        if (permissionGranted && isDeviceLocationEnabled(context)) {
            try {
                val req = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 10000L)
                    .setMinUpdateDistanceMeters(300f)
                    .build()
                callback = object : LocationCallback() {
                    override fun onLocationResult(result: LocationResult) {
                        val loc = result.lastLocation ?: return
                        val pt = GeoPoint(loc.latitude, loc.longitude)
                        gpsPoint = pt
                        gpsAccuracyMeters = if (loc.hasAccuracy()) loc.accuracy else null
                        locationStatus = "granted"
                        if (!hasAutoCenteredOnGps && manualAreaPoint == null) {
                            hasAutoCenteredOnGps = true
                            mapViewRef?.controller?.setZoom(GPS_FOCUS_ZOOM)
                            mapViewRef?.controller?.animateTo(pt)
                            fetchNearby(pt, radiusKm)
                        }
                    }
                }
                fusedClient.requestLocationUpdates(req, callback, Looper.getMainLooper())
            } catch (_: SecurityException) {
            }
        }
        onDispose {
            callback?.let { fusedClient.removeLocationUpdates(it) }
        }
    }

    // Poll active ambulance trip location every 4 seconds; stop automatically on completion
    LaunchedEffect(activeTrip?.optString("id")) {
        val tripId = activeTrip?.optString("id") ?: return@LaunchedEffect
        while (tripId.isNotBlank()) {
            try {
                val res = ApiClient.get("/emergency/trip/$tripId")
                val trip = res.optJSONObject("trip")
                if (trip != null) {
                    activeTrip = trip
                    val conn = trip.optString("connectivity_status", "LIVE")
                    if (conn != "LIVE") {
                        statusText = "Ambulance GPS signal $conn — showing last known location."
                    }
                    if (trip.optString("status") in listOf("completed", "cancelled")) {
                        if (driverSharing) {
                            context.stopService(Intent(context, LocationTrackingService::class.java))
                            driverSharing = false
                        }
                        break
                    }
                }
            } catch (_: Exception) {
            }
            delay(4000)
        }
    }

    DisposableEffect(Unit) {
        onDispose {
            mapViewRef?.onPause()
            mapViewRef?.onDetach()
            mapViewRef = null
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("SMARTCARE OpenStreetMap", fontWeight = FontWeight.Bold) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back")
                    }
                },
                actions = {
                    IconButton(onClick = {
                        if (!permissionGranted) {
                            permLauncher.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
                        } else {
                            manualAreaPoint = null
                            requestFreshGpsLocation(forceRecenter = true)
                        }
                    }) {
                        Icon(Icons.Default.MyLocation, contentDescription = "My Current Location")
                    }
                }
            )
        }
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            Box(Modifier.fillMaxWidth().height(340.dp)) {
                AndroidView(
                    modifier = Modifier.fillMaxSize(),
                    factory = { ctx ->
                        MapView(ctx).apply {
                            setTileSource(TileSourceFactory.MAPNIK)
                            setMultiTouchControls(true)
                            // Neutral India view ONLY when GPS not yet locked; immediately overridden when GPS arrives
                            val initPt = gpsPoint ?: manualAreaPoint ?: NEUTRAL_INDIA_CENTER
                            val initZoom = if (gpsPoint != null || manualAreaPoint != null) GPS_FOCUS_ZOOM else NEUTRAL_INDIA_ZOOM
                            controller.setZoom(initZoom)
                            controller.setCenter(initPt)
                            if (darkTheme) {
                                overlayManager.tilesOverlay.setColorFilter(TilesOverlay.INVERT_COLORS)
                            }
                            onResume()
                            mapViewRef = this
                        }
                    },
                    update = { map ->
                        map.overlays.clear()
                        if (darkTheme) {
                            map.overlayManager.tilesOverlay.setColorFilter(TilesOverlay.INVERT_COLORS)
                        } else {
                            map.overlayManager.tilesOverlay.setColorFilter(null)
                        }

                        // Translucent blue accuracy circle + Blue User GPS marker
                        gpsPoint?.let { pt ->
                            val acc = (gpsAccuracyMeters ?: 0f).toDouble()
                            if (acc > 0.0) {
                                val circlePts = Polygon.pointsAsCircle(pt, acc.coerceAtMost(5000.0))
                                map.overlays.add(Polygon(map).apply {
                                    points = circlePts
                                    fillPaint.color = AndroidColor.argb(38, 37, 99, 235)
                                    outlinePaint.color = AndroidColor.rgb(37, 99, 235)
                                    outlinePaint.strokeWidth = 3f
                                })
                            }
                            map.overlays.add(Marker(map).apply {
                                position = pt
                                title = "Your Current Location (GPS)"
                                snippet = "Accuracy: ~${gpsAccuracyMeters?.toInt() ?: "?"} m"
                                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_BOTTOM)
                            })
                        }

                        // Distinct Manual Searched Area marker (not live GPS)
                        manualAreaPoint?.let { mpt ->
                            map.overlays.add(Marker(map).apply {
                                position = mpt
                                title = "Searched Area (Manual)"
                                snippet = "Not your live GPS location"
                                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_BOTTOM)
                            })
                        }

                        // Nearby Hospital markers
                        hospitals.forEach { h ->
                            val lat = h.optDouble("latitude", Double.NaN)
                            val lng = h.optDouble("longitude", Double.NaN)
                            if (!lat.isNaN() && !lng.isNaN()) {
                                map.overlays.add(Marker(map).apply {
                                    position = GeoPoint(lat, lng)
                                    title = h.optString("name")
                                    snippet = "${h.optDouble("distance_km")} km • ${h.optString("trauma_level")}"
                                    setOnMarkerClickListener { m, _ ->
                                        selectedHospital = h
                                        m.showInfoWindow()
                                        true
                                    }
                                })
                            }
                        }

                        // Live ambulance marker
                        activeTrip?.let { t ->
                            val aLat = t.optDouble("ambulance_lat", Double.NaN)
                            val aLng = t.optDouble("ambulance_lng", Double.NaN)
                            if (!aLat.isNaN() && !aLng.isNaN()) {
                                map.overlays.add(Marker(map).apply {
                                    position = GeoPoint(aLat, aLng)
                                    title = "Ambulance ${t.optString("vehicle_number")}"
                                    snippet = "${t.optString("status")} • ETA ${t.optInt("eta_minutes")}m"
                                })
                            }
                        }

                        if (routePoints.size > 1) {
                            map.overlays.add(Polyline(map).apply {
                                setPoints(routePoints)
                                outlinePaint.color = AndroidColor.parseColor("#2563EB")
                                outlinePaint.strokeWidth = 9f
                            })
                        }
                        map.invalidate()
                    }
                )

                // Overlay Map Controls: My Location, Search This Area, Reset, Zoom +/-
                Column(
                    modifier = Modifier.align(Alignment.TopEnd).padding(8.dp),
                    horizontalAlignment = Alignment.End,
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    SmallFloatingActionButton(
                        onClick = {
                            if (!permissionGranted) {
                                permLauncher.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
                            } else {
                                manualAreaPoint = null
                                requestFreshGpsLocation(forceRecenter = true)
                            }
                        }
                    ) {
                        Icon(Icons.Default.MyLocation, contentDescription = "My Current Location")
                    }
                    ElevatedButton(
                        onClick = {
                            val center = mapViewRef?.mapCenter
                            if (center != null) {
                                val pt = GeoPoint(center.latitude, center.longitude)
                                manualAreaPoint = pt
                                fetchNearby(pt, radiusKm)
                            }
                        },
                        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp)
                    ) {
                        Icon(Icons.Default.Search, contentDescription = null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(4.dp))
                        Text("Search This Area", style = MaterialTheme.typography.labelSmall)
                    }
                }

                Column(
                    modifier = Modifier.align(Alignment.BottomEnd).padding(8.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    SmallFloatingActionButton(onClick = { mapViewRef?.controller?.zoomIn() }) {
                        Icon(Icons.Default.Add, contentDescription = "Zoom In")
                    }
                    SmallFloatingActionButton(onClick = { mapViewRef?.controller?.zoomOut() }) {
                        Icon(Icons.Default.Remove, contentDescription = "Zoom Out")
                    }
                }
            }

            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(statusText, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)

                // Manual City / PIN Fallback when GPS permission denied or unavailable
                if (locationStatus in listOf("denied", "gps_disabled", "error")) {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedTextField(
                            value = manualQuery,
                            onValueChange = { manualQuery = it },
                            placeholder = { Text("City, State or PIN code") },
                            singleLine = true,
                            modifier = Modifier.weight(1f)
                        )
                        Button(onClick = {
                            if (manualQuery.isNotBlank()) {
                                scope.launch {
                                    try {
                                        val g = ApiClient.post("/maps/geocode", JSONObject().put("address", manualQuery.trim()))
                                        val lat = g.optDouble("lat", Double.NaN)
                                        val lng = g.optDouble("lng", Double.NaN)
                                        if (!lat.isNaN() && !lng.isNaN() && g.optBoolean("found", true)) {
                                            val pt = GeoPoint(lat, lng)
                                            manualAreaPoint = pt
                                            mapViewRef?.controller?.setZoom(13.0)
                                            mapViewRef?.controller?.animateTo(pt)
                                            fetchNearby(pt, radiusKm)
                                        } else {
                                            val enc = URLEncoder.encode(manualQuery.trim(), "UTF-8")
                                            statusText = "Could not geocode '$manualQuery'. Try a major Indian city or PIN."
                                        }
                                    } catch (e: Exception) {
                                        statusText = "Manual search error: ${e.message}"
                                    }
                                }
                            }
                        }) {
                            Text("Go")
                        }
                    }
                }

                // Configurable Search Radius Chips (2, 5, 10 [Default], 20, 50 km) + Reset
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf(2.0, 5.0, 10.0, 20.0, 50.0).forEach { r ->
                        FilterChip(
                            selected = radiusKm == r,
                            onClick = {
                                radiusKm = r
                                fetchNearby(activeOrigin, r)
                            },
                            label = { Text("${r.toInt()} km") }
                        )
                    }
                    AssistChip(
                        onClick = {
                            manualAreaPoint = null
                            radiusKm = 10.0
                            requestFreshGpsLocation(forceRecenter = true)
                        },
                        leadingIcon = { Icon(Icons.Default.Refresh, contentDescription = null, modifier = Modifier.size(16.dp)) },
                        label = { Text("Reset") }
                    )
                }

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { fetchNearby(activeOrigin, radiusKm, emergencyOnly = false) }) {
                        Text("Nearby")
                    }
                    Button(onClick = { fetchNearby(activeOrigin, radiusKm, emergencyOnly = true) }) {
                        Text("Emergency ERs")
                    }
                    Button(
                        colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                        onClick = {
                            val pt = activeOrigin
                            if (pt == null) {
                                statusText = "Please enable location or select a manual area before requesting SOS."
                                return@Button
                            }
                            scope.launch {
                                try {
                                    val res = ApiClient.post(
                                        "/emergency/request",
                                        JSONObject().put("lat", pt.latitude).put("lng", pt.longitude).put("category", "cardiac")
                                    )
                                    activeTrip = res.optJSONObject("trip")
                                    statusText = "Dispatched ${activeTrip?.optString("vehicle_number")} (ETA ${activeTrip?.optInt("eta_minutes")}m)"
                                } catch (e: Exception) {
                                    statusText = "SOS Error: ${e.message}"
                                }
                            }
                        }
                    ) {
                        Text("SOS")
                    }
                    if (role == "hospital_staff") {
                        OutlinedButton(onClick = {
                            val svcIntent = Intent(context, LocationTrackingService::class.java).putExtra("ambulance_id", "amb-1")
                            if (!driverSharing) {
                                ContextCompat.startForegroundService(context, svcIntent)
                                driverSharing = true
                                statusText = "Sharing real Android GPS (real_android_gps)."
                            } else {
                                context.stopService(svcIntent)
                                driverSharing = false
                                statusText = "Stopped driver GPS sharing."
                            }
                        }) {
                            Text(if (driverSharing) "Stop GPS" else "Driver GPS")
                        }
                    }
                }

                selectedHospital?.let { h ->
                    Card {
                        Row(Modifier.fillMaxWidth().padding(12.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                            Column(Modifier.weight(1f)) {
                                Text(h.optString("name"), fontWeight = FontWeight.Bold)
                                Text("${h.optDouble("distance_km")} km • ~${h.optInt("eta_minutes")} min", style = MaterialTheme.typography.bodySmall)
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                OutlinedButton(onClick = {
                                    val orig = activeOrigin
                                    if (orig == null) {
                                        statusText = "Location unavailable for routing. Enable GPS or search an area first."
                                        return@OutlinedButton
                                    }
                                    scope.launch {
                                        val res = ApiClient.post(
                                            "/maps/route",
                                            JSONObject()
                                                .put("origin_lat", orig.latitude)
                                                .put("origin_lng", orig.longitude)
                                                .put("dest_lat", h.optDouble("latitude"))
                                                .put("dest_lng", h.optDouble("longitude"))
                                                .put("travel_mode", "DRIVE")
                                        )
                                        val rte = res.getJSONObject("route")
                                        val wps = rte.optJSONArray("waypoints")
                                        val pts = mutableListOf<GeoPoint>()
                                        if (wps != null) {
                                            for (i in 0 until wps.length()) {
                                                val p = wps.getJSONObject(i)
                                                pts.add(GeoPoint(p.getDouble("lat"), p.getDouble("lng")))
                                            }
                                        }
                                        routePoints = pts
                                        statusText = "Route (${rte.optString("provider")}): ${rte.optDouble("distance_km")} km • ${rte.optInt("eta_minutes")} min"
                                    }
                                }) {
                                    Text("Route")
                                }
                                IconButton(onClick = {
                                    val orig = activeOrigin
                                    val url = if (orig != null) {
                                        "https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route=${orig.latitude}%2C${orig.longitude}%3B${h.optDouble("latitude")}%2C${h.optDouble("longitude")}"
                                    } else {
                                        "https://www.openstreetmap.org/?mlat=${h.optDouble("latitude")}&mlon=${h.optDouble("longitude")}#map=15/${h.optDouble("latitude")}/${h.optDouble("longitude")}"
                                    }
                                    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                                }) {
                                    Icon(Icons.Default.Navigation, contentDescription = "OpenStreetMap Directions")
                                }
                            }
                        }
                    }
                }

                LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(hospitals) { h ->
                        Card(onClick = { selectedHospital = h }) {
                            Row(Modifier.fillMaxWidth().padding(12.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Icon(Icons.Default.LocalHospital, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                                    Column {
                                        Text(h.optString("name"), fontWeight = FontWeight.SemiBold)
                                        Text("${h.optString("city")} • ${h.optString("trauma_level")}", style = MaterialTheme.typography.bodySmall)
                                    }
                                }
                                Text("${h.optDouble("distance_km")} km", fontWeight = FontWeight.Bold)
                            }
                        }
                    }
                }
            }
        }
    }
}
