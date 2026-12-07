package com.neuravex.app.data

import android.content.Context
import android.content.SharedPreferences

/** Non-sensitive local config (backend URL, account ID, polling interval).
 * Sensitive credentials never live here — see SecureCredentialStore. */
class AppConfigStore(context: Context) {
    private val prefs: SharedPreferences = context.getSharedPreferences("neuravex_config", Context.MODE_PRIVATE)

    var backendBaseUrl: String?
        get() = prefs.getString(KEY_BASE_URL, null)
        set(value) = prefs.edit().putString(KEY_BASE_URL, value).apply()

    var accountId: String?
        get() = prefs.getString(KEY_ACCOUNT_ID, null)
        set(value) = prefs.edit().putString(KEY_ACCOUNT_ID, value).apply()

    var pollingIntervalSeconds: Int
        get() = prefs.getInt(KEY_POLL_INTERVAL, 60)
        set(value) = prefs.edit().putInt(KEY_POLL_INTERVAL, value).apply()

    /**
     * The most recent per-asset wallet-balance diagnostic, written by
     * TradingExecutionService after every balance check and read by
     * DashboardScreen to display it persistently on-screen. This exists
     * specifically so the diagnosis doesn't depend on the user catching a
     * transient notification at the right moment — it's just always
     * there, showing the result of the last check whenever the dashboard
     * is open.
     */
    var lastBalanceDiagnostics: String?
        get() = prefs.getString(KEY_LAST_BALANCE_DIAGNOSTICS, null)
        set(value) = prefs.edit().putString(KEY_LAST_BALANCE_DIAGNOSTICS, value).apply()

    /**
     * The Polygon side of the most recent wallet-balance check, structured
     * (unlike lastBalanceDiagnostics' raw text) so DashboardScreen can
     * render a clean per-token "Tokens" list — symbol, quantity, USD
     * value — the way a wallet app like MetaMask does, instead of a
     * diagnostic log line per asset. Written by TradingExecutionService
     * alongside lastBalanceDiagnostics. Deliberately left UNCHANGED when a
     * balance check throws (see that call site) so the Dashboard keeps
     * showing the last known good holdings alongside the error text,
     * rather than the "Tokens" section going blank on a transient RPC
     * hiccup. The Ethereum-mainnet side is never stored here — DashboardScreen
     * reads that directly from its own EthereumMainnetBalanceChecker poll,
     * exactly as before (see DashboardScreen's own LaunchedEffect).
     *
     * Persisted as a simple "symbol|network|quantity|usdValue" list joined
     * by ";;" rather than JSON, to avoid pulling in a serialization
     * dependency for four plain fields. Any entry that fails to parse is
     * silently dropped rather than corrupting the whole list.
     */
    var lastHeldAssets: List<WalletHeldAsset>
        get() {
            val raw = prefs.getString(KEY_LAST_HELD_ASSETS, null) ?: return emptyList()
            if (raw.isEmpty()) return emptyList()
            return raw.split(";;").mapNotNull { entry ->
                val parts = entry.split("|")
                if (parts.size != 4) return@mapNotNull null
                try {
                    WalletHeldAsset(
                        symbol = parts[0], network = parts[1],
                        quantity = parts[2].toDouble(), usdValue = parts[3].toDouble(),
                    )
                } catch (e: NumberFormatException) {
                    null
                }
            }
        }
        set(value) = prefs.edit()
            .putString(KEY_LAST_HELD_ASSETS, value.joinToString(";;") { "${it.symbol}|${it.network}|${it.quantity}|${it.usdValue}" })
            .apply()

    /**
     * The user's own custom Polygon token (symbol, contract address,
     * decimals) — set from Settings, persisted here so it survives app
     * restarts, and loaded into PolygonTokenRegistry.setCustomToken() on
     * every app start (see MainActivity). Unlike every other token in
     * PolygonTokenRegistry, this one is NOT independently verified by
     * this app; getting the address right is the user's own
     * responsibility. All three are null/empty together, or all three
     * are set together — see setCustomToken()/clearCustomToken() below.
     */
    /** Coin list version last switched on in full; see SettingsScreen. */
    var coinDefaultsVersion: Int
        get() = prefs.getInt("coin_defaults_version", 0)
        set(value) = prefs.edit().putInt("coin_defaults_version", value).apply()

    var customTokenSymbol: String?
        get() = prefs.getString(KEY_CUSTOM_SYMBOL, null)
        private set(value) = prefs.edit().putString(KEY_CUSTOM_SYMBOL, value).apply()

    var customTokenAddress: String?
        get() = prefs.getString(KEY_CUSTOM_ADDRESS, null)
        private set(value) = prefs.edit().putString(KEY_CUSTOM_ADDRESS, value).apply()

    var customTokenDecimals: Int
        get() = prefs.getInt(KEY_CUSTOM_DECIMALS, 18)
        private set(value) = prefs.edit().putInt(KEY_CUSTOM_DECIMALS, value).apply()

    /**
     * The euro amount a simulation was started with, next to the USD
     * amount the backend stores for it ("eur|usd"). The simulation's euro
     * value is shown at the rate of its start day, so a moving EUR/USD
     * rate doesn't change a balance the bot never touched.
     */
    fun simulationStart(accountId: String): Pair<Double, Double>? {
        val parts = prefs.getString("sim_start_$accountId", null)?.split("|") ?: return null
        val eur = parts.getOrNull(0)?.toDoubleOrNull() ?: return null
        val usd = parts.getOrNull(1)?.toDoubleOrNull() ?: return null
        return eur to usd
    }

    fun setSimulationStart(accountId: String, eur: Double, usd: Double) {
        prefs.edit().putString("sim_start_$accountId", "$eur|$usd").apply()
    }

    fun setCustomToken(symbol: String, address: String, decimals: Int) {
        customTokenSymbol = symbol
        customTokenAddress = address
        customTokenDecimals = decimals
    }

    fun clearCustomToken() {
        prefs.edit().remove(KEY_CUSTOM_SYMBOL).remove(KEY_CUSTOM_ADDRESS).remove(KEY_CUSTOM_DECIMALS).apply()
    }

    /** Re-applies the persisted custom token (if any) to
     * PolygonTokenRegistry — call once on app start, since the registry
     * itself holds no state across process restarts. */
    fun applyCustomTokenToRegistry() {
        val symbol = customTokenSymbol
        val address = customTokenAddress
        if (symbol != null && address != null) {
            PolygonTokenRegistry.setCustomToken(PolygonTokenRegistry.Token(symbol, address, customTokenDecimals))
        }
    }

    fun isOnboarded(): Boolean = backendBaseUrl != null && accountId != null

    companion object {
        private const val KEY_BASE_URL = "backend_base_url"
        private const val KEY_ACCOUNT_ID = "account_id"
        private const val KEY_POLL_INTERVAL = "poll_interval_seconds"
        private const val KEY_LAST_BALANCE_DIAGNOSTICS = "last_balance_diagnostics"
        private const val KEY_LAST_HELD_ASSETS = "last_held_assets"
        private const val KEY_CUSTOM_SYMBOL = "custom_token_symbol"
        private const val KEY_CUSTOM_ADDRESS = "custom_token_address"
        private const val KEY_CUSTOM_DECIMALS = "custom_token_decimals"
    }
}
