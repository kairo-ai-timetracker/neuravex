package com.neuravex.app.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Everything the backend reports (equity, cash, P/L) is a USD-equivalent
 * figure: USDC is a dollar stablecoin, and every other token on the
 * Dashboard is priced against USDC by PolygonDexExecutionClient /
 * EthereumMainnetBalanceChecker. The Dashboard previously showed those raw
 * dollar numbers with a "€" symbol — same digits, wrong currency, off by
 * whatever EUR/USD happens to be. This converts before display.
 *
 * Frankfurter (ECB reference rates, free, keyless) is used rather than a
 * crypto price API, since this is a plain fiat conversion. Cached for 15
 * minutes in memory — FX rates don't move fast enough to justify fetching
 * on every 15s poll — with the last successfully-fetched rate reused as
 * the fallback if a later fetch fails, so a brief network hiccup doesn't
 * suddenly change what's on screen.
 */
object CurrencyConverter {

    // Only used if this process has NEVER fetched a live rate yet AND the
    // very first fetch fails. Clearly approximate — replaced the moment a
    // live fetch succeeds.
    private const val FALLBACK_USD_TO_EUR = 0.92
    private const val CACHE_MS = 15 * 60_000L

    @Volatile private var cachedRate: Double? = null
    @Volatile private var cachedAtMs: Long = 0

    suspend fun getUsdToEurRate(): Double = withContext(Dispatchers.IO) {
        val now = System.currentTimeMillis()
        val cached = cachedRate
        if (cached != null && now - cachedAtMs < CACHE_MS) return@withContext cached
        try {
            val body = httpGet("https://api.frankfurter.app/latest?from=USD&to=EUR")
            val rate = JSONObject(body).getJSONObject("rates").getDouble("EUR")
            cachedRate = rate
            cachedAtMs = now
            rate
        } catch (e: Exception) {
            // Best-effort: reuse whatever was last fetched successfully,
            // however old, rather than the hardcoded fallback — a stale
            // real rate is closer to correct than a guess baked in at
            // build time.
            cached ?: FALLBACK_USD_TO_EUR
        }
    }

    suspend fun usdToEur(usd: Double): Double = usd * getUsdToEurRate()

    /**
     * The rate for a SIMULATION: fixed at its start, so €10.000 stays
     * €10.000 until the bot actually trades — only its results move the
     * euro value, not EUR/USD. Uses the euro amount saved at the reset;
     * for a simulation reset before this existed (or on another phone) it
     * takes the start amount at today's rate, rounded to the amount the
     * user will have typed, and saves that.
     */
    suspend fun simulationRate(store: AppConfigStore, accountId: String, startUsd: Double): Double {
        if (startUsd <= 0) return getUsdToEurRate()
        store.simulationStart(accountId)?.let { (eur, usd) ->
            if (kotlin.math.abs(usd - startUsd) < 0.01) return eur / usd
        }
        val eur = typedAmount(startUsd * getUsdToEurRate())
        store.setSimulationStart(accountId, eur, startUsd)
        return eur / startUsd
    }

    /** 9941.13 → 10000, 1193 → 1200: the round amount within 3%, if any. */
    fun typedAmount(eur: Double): Double {
        for (step in listOf(1000.0, 100.0, 10.0)) {
            val rounded = kotlin.math.round(eur / step) * step
            if (rounded > 0 && kotlin.math.abs(rounded - eur) / eur <= 0.03) return rounded
        }
        return eur
    }

    private fun httpGet(url: String): String {
        val connection = URL(url).openConnection() as HttpURLConnection
        try {
            connection.connectTimeout = 8_000
            connection.readTimeout = 8_000
            connection.requestMethod = "GET"
            if (connection.responseCode !in 200..299) error("HTTP ${connection.responseCode}")
            return connection.inputStream.bufferedReader().use { it.readText() }
        } finally {
            connection.disconnect()
        }
    }
}
