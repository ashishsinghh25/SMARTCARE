package com.smartcare.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.smartcare.app.core.ApiClient
import kotlinx.coroutines.launch
import org.json.JSONObject

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LoginScreen(
    onToggleTheme: () -> Unit,
    onNavigateRegister: () -> Unit,
    onAuthenticated: (JSONObject) -> Unit
) {
    val scope = rememberCoroutineScope()
    var identifier by remember { mutableStateOf("patient@smartcare.in") }
    var password by remember { mutableStateOf("SmartCare@2026") }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("SMARTCARE Sign In", fontWeight = FontWeight.Bold) },
                actions = { IconButton(onClick = onToggleTheme) { Icon(Icons.Default.Brightness6, contentDescription = "Theme") } }
            )
        }
    ) { pad ->
        Column(Modifier.padding(pad).padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("One Platform. Complete Healthcare. Smarter Decisions.", style = MaterialTheme.typography.bodyMedium)
            if (error != null) Text(error!!, color = MaterialTheme.colorScheme.error)
            OutlinedTextField(value = identifier, onValueChange = { identifier = it }, label = { Text("Email or Mobile") }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = password, onValueChange = { password = it }, label = { Text("Password") }, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
            Button(
                enabled = !loading,
                onClick = {
                    scope.launch {
                        loading = true
                        error = null
                        try {
                            val res = ApiClient.post("/auth/login", JSONObject().put("identifier", identifier).put("password", password))
                            ApiClient.authToken = res.getString("access_token")
                            onAuthenticated(res.getJSONObject("user"))
                        } catch (e: Exception) {
                            error = e.message
                        } finally {
                            loading = false
                        }
                    }
                },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(if (loading) "Signing in..." else "Sign In")
            }
            TextButton(onClick = onNavigateRegister, modifier = Modifier.fillMaxWidth()) {
                Text("Create New Account (Patient / Doctor / Hospital)")
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PatientDashboardScreen(
    user: JSONObject,
    onToggleTheme: () -> Unit,
    onOpenMaps: () -> Unit = {},
    onLogout: () -> Unit
) {
    val scope = rememberCoroutineScope()
    var statusMessage by remember { mutableStateOf<String?>(null) }
    val modules = listOf(
        "Nearby Hospitals" to Icons.Default.LocalHospital,
        "Book Appointment" to Icons.Default.CalendarMonth,
        "AI Health Assistant" to Icons.Default.AutoAwesome,
        "Report OCR Analyzer" to Icons.Default.Description,
        "Medical Vault" to Icons.Default.FolderShared,
        "ABHA & Benefits Hub" to Icons.Default.VerifiedUser,
        "Medicine Reminders" to Icons.Default.Medication,
        "Telemedicine & Care" to Icons.Default.VideoCall
    )

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Hi, ${user.optString("full_name", "Patient")}", fontWeight = FontWeight.Bold) },
                actions = {
                    IconButton(onClick = onToggleTheme) { Icon(Icons.Default.Brightness6, contentDescription = "Theme") }
                    IconButton(onClick = onLogout) { Icon(Icons.Default.Logout, contentDescription = "Logout") }
                }
            )
        }
    ) { pad ->
        Column(Modifier.padding(pad).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.error.copy(alpha = 0.12f))) {
                Row(Modifier.fillMaxWidth().padding(16.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                    Column(Modifier.weight(1f)) {
                        Text("Emergency SOS", color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.Bold)
                        Text("Dispatch GPS request & ambulance (DEMO / SIMULATED)", style = MaterialTheme.typography.bodySmall)
                    }
                    Button(
                        colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                        onClick = {
                            scope.launch {
                                try {
                                    val res = ApiClient.post("/emergency/request", JSONObject().put("lat", 12.9784).put("lng", 77.6408))
                                    val trip = res.optJSONObject("trip")
                                    statusMessage = "SOS Dispatched: ${trip?.optString("vehicle_number")} (${trip?.optString("gps_label")})"
                                } catch (e: Exception) {
                                    statusMessage = "Error: ${e.message}"
                                }
                            }
                        }
                    ) { Text("SOS") }
                }
            }
            if (statusMessage != null) Text(statusMessage!!, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
            LazyVerticalGrid(
                columns = GridCells.Fixed(2),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                items(modules) { (title, icon) ->
                    Card(onClick = {
                        if (title == "Nearby Hospitals") onOpenMaps()
                        else statusMessage = "Connected module ready: $title"
                    }) {
                        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Icon(icon, contentDescription = title, tint = MaterialTheme.colorScheme.primary)
                            Text(title, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            }
        }
    }
}
