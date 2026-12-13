package com.smartcare.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.*
import com.smartcare.app.core.ApiClient
import com.smartcare.app.ui.screens.LoginScreen
import com.smartcare.app.ui.screens.MapsAndTrackingScreen
import com.smartcare.app.ui.screens.PatientDashboardScreen
import com.smartcare.app.ui.screens.WelcomeRegisterScreen
import com.smartcare.app.ui.theme.SmartCareTheme
import com.smartcare.app.ui.theme.SmartCareThemeMode
import org.json.JSONObject

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            var themeMode by remember { mutableStateOf(SmartCareThemeMode.SYSTEM) }
            var currentUser by remember { mutableStateOf<JSONObject?>(null) }
            var screen by remember { mutableStateOf("login") }

            val cycleTheme = {
                themeMode = when (themeMode) {
                    SmartCareThemeMode.LIGHT -> SmartCareThemeMode.DARK
                    SmartCareThemeMode.DARK -> SmartCareThemeMode.SYSTEM
                    SmartCareThemeMode.SYSTEM -> SmartCareThemeMode.LIGHT
                }
            }

            SmartCareTheme(themeMode = themeMode) {
                when {
                    currentUser != null && screen == "maps" -> MapsAndTrackingScreen(
                        role = currentUser!!.optString("role", "patient"),
                        onBack = { screen = "dashboard" }
                    )
                    currentUser != null -> PatientDashboardScreen(
                        user = currentUser!!,
                        onToggleTheme = cycleTheme,
                        onOpenMaps = { screen = "maps" },
                        onLogout = {
                            ApiClient.authToken = null
                            currentUser = null
                            screen = "login"
                        }
                    )
                    screen == "register" -> WelcomeRegisterScreen(
                        onToggleTheme = cycleTheme,
                        onNavigateLogin = { screen = "login" },
                        onAuthenticated = { currentUser = it }
                    )
                    else -> LoginScreen(
                        onToggleTheme = cycleTheme,
                        onNavigateRegister = { screen = "register" },
                        onAuthenticated = { currentUser = it }
                    )
                }
            }
        }
    }
}
