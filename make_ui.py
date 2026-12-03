import os

os.makedirs("app/src/main/java/uz/revilend/aifocuslock", exist_ok=True)

code = """package uz.revilend.aifocuslock

import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import kotlinx.coroutines.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

class MainActivity : AppCompatActivity() {

    private val client = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .build()

    private val scope = CoroutineScope(Dispatchers.Main + SupervisorJob())
    private lateinit var prefs: android.content.SharedPreferences

    private lateinit var statusText: TextView
    private lateinit var chatScroll: ScrollView
    private lateinit var chatContainer: LinearLayout
    private lateinit var inputBox: EditText
    private lateinit var sendBtn: Button
    private lateinit var authLayout: LinearLayout
    private lateinit var mainLayout: LinearLayout

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = getSharedPreferences("focus_lock_prefs", MODE_PRIVATE)
        buildUI()
        handleDeepLink(intent)
        refreshScreenState()
        checkGitHubUpdate(silent = true)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleDeepLink(intent)
        refreshScreenState()
    }

    private fun handleDeepLink(intent: Intent?) {
        val fragment = intent?.data?.fragment ?: return
        val token = fragment.split("&").mapNotNull {
            val p = it.split("=")
            if (p.size == 2 && p[0] == "access_token") p[1] else null
        }.firstOrNull()
        if (!token.isNullOrEmpty()) {
            prefs.edit().putString("access_token", token).apply()
            Toast.makeText(this, "Muvaffaqiyatli kirildi!", Toast.LENGTH_SHORT).show()
        }
    }

    private fun buildUI() {
        val root = FrameLayout(this).apply { setBackgroundColor(Color.parseColor("#0D1117")) }

        authLayout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(48, 48, 48, 48)
        }

        val title = TextView(this).apply {
            text = "FocusLock AI"
            textSize = 30f
            setTextColor(Color.WHITE)
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
        }
        val sub = TextView(this).apply {
            text = "Vazifani bajar — ilovalarni och.\\nYeni İstanbul A1/A2 • B2 maqsad"
            textSize = 14f
            setTextColor(Color.parseColor("#8B949E"))
            gravity = Gravity.CENTER
            setPadding(0, 16, 0, 48)
        }
        val emailBox = EditText(this).apply {
            hint = "Email manzilingiz"
            setHintTextColor(Color.GRAY)
            setTextColor(Color.WHITE)
            inputType = InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
            setPadding(32, 28, 32, 28)
            background = roundBg("#161B22", 24f)
        }
        val passBox = EditText(this).apply {
            hint = "Parol (kamida 6 belgi)"
            setHintTextColor(Color.GRAY)
            setTextColor(Color.WHITE)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            setPadding(32, 28, 32, 28)
            background = roundBg("#161B22", 24f)
        }
        val loginBtn = Button(this).apply {
            text = "Kirish"
            setTextColor(Color.WHITE)
            background = roundBg("#238636", 24f)
            setOnClickListener {
                val e = emailBox.text.toString().trim()
                val p = passBox.text.toString().trim()
                if (e.isNotEmpty() && p.length >= 6) authEmail(e, p, false)
            }
        }
        val regBtn = Button(this).apply {
            text = "Roʻyxatdan oʻtish"
            setTextColor(Color.parseColor("#58A6FF"))
            background = roundBg("#161B22", 24f)
            setOnClickListener {
                val e = emailBox.text.toString().trim()
                val p = passBox.text.toString().trim()
                if (e.isNotEmpty() && p.length >= 6) authEmail(e, p, true)
            }
        }
        val googleBtn = Button(this).apply {
            text = "Google orqali kirish"
            setTextColor(Color.BLACK)
            background = roundBg("#F0F6FC", 24f)
            setOnClickListener {
                val url = "${BuildConfig.SUPABASE_URL}/auth/v1/authorize?provider=google&redirect_to=uz.revilend.aifocuslock://auth-callback"
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
            }
        }

        authLayout.addView(title)
        authLayout.addView(sub)
        authLayout.addView(emailBox, lp(20))
        authLayout.addView(passBox, lp(28))
        authLayout.addView(loginBtn, lp(16))
        authLayout.addView(regBtn, lp(16))
        authLayout.addView(googleBtn, lp(16))

        mainLayout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            visibility = View.GONE
        }

        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(32, 28, 32, 28)
            setBackgroundColor(Color.parseColor("#161B22"))
        }
        statusText = TextView(this).apply {
            text = "🔒 Qulflangan"
            textSize = 15f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F85149"))
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        val permBtn = Button(this).apply {
            text = "Ruxsat"
            textSize = 12f
            setTextColor(Color.WHITE)
            background = roundBg("#30363D", 18f)
            setOnClickListener {
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                Toast.makeText(context, "FocusLock AI ni yoqing", Toast.LENGTH_LONG).show()
            }
        }
        val setBtn = Button(this).apply {
            text = "⚙"
            textSize = 15f
            setTextColor(Color.WHITE)
            background = roundBg("#30363D", 18f)
            setOnClickListener { openSettings() }
        }
        topBar.addView(statusText)
        topBar.addView(permBtn, LinearLayout.LayoutParams(-2, -2).apply { marginEnd = 12 })
        topBar.addView(setBtn, LinearLayout.LayoutParams(110, -2))

        chatScroll = ScrollView(this).apply {
            layoutParams = LinearLayout.LayoutParams(-1, 0, 1f)
            setPadding(24, 24, 24, 24)
        }
        chatContainer = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        chatScroll.addView(chatContainer)

        val bottomBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(20, 16, 20, 20)
            setBackgroundColor(Color.parseColor("#161B22"))
        }
        inputBox = EditText(this).apply {
            hint = "Javob yozing yoki 'Dars ber' deng..."
            setHintTextColor(Color.GRAY)
            setTextColor(Color.WHITE)
            setPadding(28, 22, 28, 22)
            background = roundBg("#0D1117", 24f)
            layoutParams = LinearLayout.LayoutParams(0, -2, 1f).apply { marginEnd = 14 }
        }
        sendBtn = Button(this).apply {
            text = "➤"
            setTextColor(Color.WHITE)
            background = roundBg("#238636", 24f)
            setOnClickListener {
                val m = inputBox.text.toString().trim()
                if (m.isNotEmpty()) {
                    inputBox.setText("")
                    sendChat(m)
                }
            }
        }
        bottomBar.addView(inputBox)
        bottomBar.addView(sendBtn, LinearLayout.LayoutParams(130, -2))

        mainLayout.addView(topBar)
        mainLayout.addView(chatScroll)
        mainLayout.addView(bottomBar)

        root.addView(authLayout)
        root.addView(mainLayout)
        setContentView(root)
    }

    private fun refreshScreenState() {
        val t = prefs.getString("access_token", null)
        if (t.isNullOrEmpty()) {
            authLayout.visibility = View.VISIBLE
            mainLayout.visibility = View.GONE
        } else {
            authLayout.visibility = View.GONE
            mainLayout.visibility = View.VISIBLE
            updateBanner()
            if (chatContainer.childCount == 0) {
                addBubble("Salom! «Dars boshlaymiz» deb yozing. Vazifani 85%+ toʻgʻri bajarsangiz, ilovalar 45 daqiqaga ochiladi.", false)
            }
        }
    }

    private fun updateBanner() {
        val until = prefs.getLong("unlocked_until_ms", 0L)
        val min = ((until - System.currentTimeMillis()) / 60000L).toInt()
        if (min > 0) {
            statusText.text = "🔓 Ochiq ($min daq qoldi)"
            statusText.setTextColor(Color.parseColor("#3FB950"))
        } else {
            statusText.text = "🔒 Qulflangan • v${BuildConfig.VERSION_NAME}"
            statusText.setTextColor(Color.parseColor("#F85149"))
        }
    }

    private fun addBubble(txt: String, isUser: Boolean) {
        val tv = TextView(this).apply {
            text = txt
            textSize = 15f
            setTextColor(Color.WHITE)
            setPadding(32, 24, 32, 24)
            background = roundBg(if (isUser) "#1F6FEB" else "#21262D", 28f)
        }
        val p = LinearLayout.LayoutParams(-2, -2).apply {
            gravity = if (isUser) Gravity.END else Gravity.START
            bottomMargin = 18
            if (isUser) marginStart = 80 else marginEnd = 80
        }
        chatContainer.addView(tv, p)
        chatScroll.post { chatScroll.fullScroll(View.FOCUS_DOWN) }
    }

    private fun authEmail(email: String, pass: String, isSignUp: Boolean) {
        scope.launch {
            try {
                val ep = if (isSignUp) "signup" else "token?grant_type=password"
                val body = JSONObject().put("email", email).put("password", pass)
                    .toString().toRequestBody("application/json".toMediaType())
                val req = Request.Builder()
                    .url("${BuildConfig.SUPABASE_URL}/auth/v1/$ep")
                    .addHeader("apikey", BuildConfig.SUPABASE_ANON_KEY)
                    .addHeader("Content-Type", "application/json")
                    .post(body).build()
                val res = withContext(Dispatchers.IO) { client.newCall(req).execute().use { it.body?.string() ?: "{}" } }
                val j = JSONObject(res)
                val tok = j.optString("access_token")
                if (tok.isNotEmpty()) {
                    prefs.edit().putString("access_token", tok).apply()
                    refreshScreenState()
                } else {
                    Toast.makeText(this@MainActivity, j.optString("msg", "Xatolik"), Toast.LENGTH_LONG).show()
                }
            } catch (e: Exception) {
                Toast.makeText(this@MainActivity, e.message, Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun sendChat(msg: String) {
        addBubble(msg, true)
        sendBtn.isEnabled = false
        scope.launch {
            try {
                val tok = prefs.getString("access_token", "") ?: ""
                val prov = prefs.getString("ai_provider", "groq") ?: "groq"
                val key = prefs.getString("custom_api_key", "") ?: ""
                val subj = prefs.getString("subject", "Turk tili (Yeni İstanbul A1/A2)") ?: "Turk tili (Yeni İstanbul A1/A2)"
                val payload = JSONObject().put("message", msg).put("subject", subj).put("provider", prov)
                val rb = Request.Builder()
                    .url("${BuildConfig.BACKEND_URL}/api/chat")
                    .addHeader("Authorization", "Bearer $tok")
                    .addHeader("x-ai-provider", prov)
                    .addHeader("Content-Type", "application/json")
                    .post(payload.toString().toRequestBody("application/json".toMediaType()))
                if (key.isNotEmpty()) rb.addHeader("x-api-key", key)
                val resp = withContext(Dispatchers.IO) { client.newCall(rb.build()).execute() }
                val j = JSONObject(resp.body?.string() ?: "{}")
                if (resp.isSuccessful) {
                    addBubble(j.optString("reply", ""), false)
                    val mins = j.optInt("unlockedMinutes", 0)
                    if (j.optBoolean("unlocked", false) && mins > 0) {
                        prefs.edit().putLong("unlocked_until_ms", System.currentTimeMillis() + mins * 60_000L).apply()
                        updateBanner()
                    }
                } else if (resp.code == 401) {
                    prefs.edit().remove("access_token").apply()
                    refreshScreenState()
                } else {
                    addBubble("⚠ ${j.optString("error", "Xato")}", false)
                }
            } catch (e: Exception) {
                addBubble("⚠ ${e.message}", false)
            } finally {
                sendBtn.isEnabled = true
            }
        }
    }

    private fun openSettings() {
        val lay = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(40, 24, 40, 16) }
        val subjBox = EditText(this).apply { setText(prefs.getString("subject", "Turk tili (Yeni İstanbul A1/A2)")) }
        val provSp = Spinner(this).apply {
            val arr = arrayOf("groq", "gemini", "openrouter")
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, arr)
            setSelection(arr.indexOf(prefs.getString("ai_provider", "groq")).coerceAtLeast(0))
        }
        val keyBox = EditText(this).apply { hint = "Shaxsiy API Key"; setText(prefs.getString("custom_api_key", "")) }
        val updBtn = Button(this).apply { text = "Yangilanishni tekshirish"; setOnClickListener { checkGitHubUpdate(false) } }
        val outBtn = Button(this).apply {
            text = "Chiqish"; setTextColor(Color.RED)
            setOnClickListener { prefs.edit().remove("access_token").apply(); refreshScreenState() }
        }
        lay.addView(subjBox); lay.addView(provSp); lay.addView(keyBox); lay.addView(updBtn); lay.addView(outBtn)
        AlertDialog.Builder(this).setTitle("Sozlamalar").setView(lay)
            .setPositiveButton("Saqlash") { _, _ ->
                prefs.edit()
                    .putString("subject", subjBox.text.toString().trim())
                    .putString("ai_provider", provSp.selectedItem.toString())
                    .putString("custom_api_key", keyBox.text.toString().trim()).apply()
            }.setNegativeButton("Bekor", null).show()
    }

    private fun checkGitHubUpdate(silent: Boolean) {
        scope.launch {
            try {
                val req = Request.Builder().url("https://api.github.com/repos/${BuildConfig.GITHUB_REPO}/releases/latest").build()
                val raw = withContext(Dispatchers.IO) { client.newCall(req).execute().use { if (it.isSuccessful) it.body?.string() else null } }
                if (raw == null) {
                    if (!silent) Toast.makeText(this@MainActivity, "Reliz topilmadi", Toast.LENGTH_SHORT).show()
                    return@launch
                }
                val j = JSONObject(raw)
                val tag = j.optString("tag_name", "").removePrefix("v")
                if (tag.isNotEmpty() && tag != BuildConfig.VERSION_NAME) {
                    val assets = j.optJSONArray("assets") ?: JSONArray()
                    for (i in 0 until assets.length()) {
                        val a = assets.getJSONObject(i)
                        if (a.optString("name").endsWith(".apk")) {
                            val url = a.optString("browser_download_url")
                            AlertDialog.Builder(this@MainActivity).setTitle("Yangi versiya v$tag")
                                .setPositiveButton("Yuklash") { _, _ -> startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
                                .setNegativeButton("Keyinroq", null).show()
                            break
                        }
                    }
                } else if (!silent) {
                    Toast.makeText(this@MainActivity, "Eng oxirgi versiya", Toast.LENGTH_SHORT).show()
                }
            } catch (_: Exception) {}
        }
    }

    private fun roundBg(hex: String, r: Float) = GradientDrawable().apply { setColor(Color.parseColor(hex)); cornerRadius = r }
    private fun lp(mb: Int) = LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = mb }
    override fun onDestroy() { super.onDestroy(); scope.cancel() }
}
"""

with open("app/src/main/java/uz/revilend/aifocuslock/MainActivity.kt", "w", encoding="utf-8") as f:
    f.write(code.strip() + "\n")
  
