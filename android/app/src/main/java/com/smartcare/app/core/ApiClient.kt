package com.smartcare.app.core

import com.smartcare.app.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.util.concurrent.TimeUnit

object ApiClient {
    private val client = OkHttpClient.Builder()
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .build()

    private val jsonMedia = "application/json; charset=utf-8".toMediaType()
    var authToken: String? = null

    private fun execute(reqBuilder: Request.Builder): JSONObject {
        reqBuilder.addHeader("Accept", "application/json")
        authToken?.let { reqBuilder.addHeader("Authorization", "Bearer $it") }
        try {
            client.newCall(reqBuilder.build()).execute().use { resp ->
                val raw = resp.body?.string().orEmpty()
                val parsed = try {
                    if (raw.isNotBlank()) JSONObject(raw) else JSONObject()
                } catch (_: Exception) {
                    JSONObject()
                }
                if (!resp.isSuccessful) {
                    val msg = parsed.optString("error").ifBlank {
                        when {
                            resp.code == 401 -> "Incorrect email or password."
                            resp.code >= 500 -> "Authentication service is temporarily unavailable."
                            else -> "Request failed (${resp.code})."
                        }
                    }
                    throw IllegalStateException(msg)
                }
                return parsed
            }
        } catch (e: SocketTimeoutException) {
            throw IllegalStateException("Request timed out while connecting to SMARTCARE server.", e)
        } catch (e: ConnectException) {
            throw IllegalStateException("Unable to connect to SMARTCARE server (${BuildConfig.API_BASE_URL}).", e)
        } catch (e: UnknownHostException) {
            throw IllegalStateException("Check your network connection and server address.", e)
        } catch (e: IOException) {
            throw IllegalStateException("Network error while reaching SMARTCARE server.", e)
        }
    }

    suspend fun post(path: String, body: JSONObject): JSONObject = withContext(Dispatchers.IO) {
        execute(Request.Builder().url("${BuildConfig.API_BASE_URL}$path").post(body.toString().toRequestBody(jsonMedia)))
    }

    suspend fun put(path: String, body: JSONObject): JSONObject = withContext(Dispatchers.IO) {
        execute(Request.Builder().url("${BuildConfig.API_BASE_URL}$path").put(body.toString().toRequestBody(jsonMedia)))
    }

    suspend fun patch(path: String, body: JSONObject): JSONObject = withContext(Dispatchers.IO) {
        execute(Request.Builder().url("${BuildConfig.API_BASE_URL}$path").patch(body.toString().toRequestBody(jsonMedia)))
    }

    suspend fun get(path: String): JSONObject = withContext(Dispatchers.IO) {
        execute(Request.Builder().url("${BuildConfig.API_BASE_URL}$path").get())
    }
}
