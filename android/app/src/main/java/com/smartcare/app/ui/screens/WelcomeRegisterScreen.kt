package com.smartcare.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Brightness6
import androidx.compose.material.icons.filled.LocalHospital
import androidx.compose.material.icons.filled.MedicalServices
import androidx.compose.material.icons.filled.Person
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
fun WelcomeRegisterScreen(
    onToggleTheme: () -> Unit,
    onNavigateLogin: () -> Unit,
    onAuthenticated: (JSONObject) -> Unit
) {
    val scope = rememberCoroutineScope()
    var selectedRole by remember { mutableStateOf<String?>(null) }
    var fullName by remember { mutableStateOf("") }
    var email by remember { mutableStateOf("") }
    var phone by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var extraField by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("SMARTCARE", fontWeight = FontWeight.Bold) },
                actions = {
                    IconButton(onClick = onToggleTheme) {
                        Icon(Icons.Default.Brightness6, contentDescription = "Toggle Theme")
                    }
                }
            )
        }
    ) { pad ->
        Column(
            modifier = Modifier
                .padding(pad)
                .padding(16.dp)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text("Welcome to SMARTCARE. How would you like to register?", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)

            val cards = listOf(
                Triple("patient", "Patient", Icons.Default.Person),
                Triple("doctor", "Doctor", Icons.Default.MedicalServices),
                Triple("hospital_admin", "Hospital / Healthcare Institution", Icons.Default.LocalHospital)
            )
            cards.forEach { (roleId, label, icon) ->
                OutlinedCard(
                    onClick = { selectedRole = roleId },
                    colors = CardDefaults.outlinedCardColors(
                        containerColor = if (selectedRole == roleId) MaterialTheme.colorScheme.surfaceVariant else MaterialTheme.colorScheme.surface
                    ),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Row(Modifier.padding(16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Icon(icon, contentDescription = label, tint = MaterialTheme.colorScheme.primary)
                        Text(label, fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            if (selectedRole != null) {
                if (error != null) Text(error!!, color = MaterialTheme.colorScheme.error)
                OutlinedTextField(value = fullName, onValueChange = { fullName = it }, label = { Text("Full Name") }, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(value = email, onValueChange = { email = it }, label = { Text("Email") }, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(value = phone, onValueChange = { phone = it }, label = { Text("Mobile") }, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(value = password, onValueChange = { password = it }, label = { Text("Password") }, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
                if (selectedRole == "doctor") {
                    OutlinedTextField(value = extraField, onValueChange = { extraField = it }, label = { Text("Medical Registration Number") }, modifier = Modifier.fillMaxWidth())
                } else if (selectedRole == "hospital_admin") {
                    OutlinedTextField(value = extraField, onValueChange = { extraField = it }, label = { Text("Hospital Name") }, modifier = Modifier.fillMaxWidth())
                }

                Button(
                    enabled = !loading,
                    onClick = {
                        scope.launch {
                            loading = true
                            error = null
                            try {
                                val body = JSONObject().apply {
                                    put("role", selectedRole)
                                    put("full_name", fullName)
                                    put("email", email)
                                    put("phone", phone)
                                    put("password", password)
                                    if (selectedRole == "doctor") put("medical_registration_number", extraField)
                                    if (selectedRole == "hospital_admin") put("hospital_name", extraField)
                                }
                                val res = ApiClient.post("/auth/register", body)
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
                    Text(if (loading) "Creating Account..." else "Complete Registration")
                }
            }

            TextButton(onClick = onNavigateLogin, modifier = Modifier.fillMaxWidth()) {
                Text("Already registered? Sign In")
            }
        }
    }
}
