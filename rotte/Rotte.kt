import app.regata.core.*
import java.io.File
import java.util.Locale
import java.util.concurrent.Executors

/* Un lavoro per riga (tabulazioni): id, polare, grib, lat, lon, ora di partenza (s), prime boe già passate, file d'uscita.
   La riga "vento" scrive il campo di vento per la pagina: vento, grib, file d'uscita. */
val S = PassMode.STARBOARD; val P = PassMode.PORT
val VIA = listOf(PathPoint(-33.8295, 151.28033, S, 0.1), PathPoint(-33.837, 151.30233, S, 0.1), PathPoint(-43.25, 148.0, S, 0.3),
    PathPoint(-43.05833, 147.41667, S, 0.1), PathPoint(-42.91333, 147.36667, P, 0.1))
val FINE = LatLon(-42.88667, 147.34167)
fun n(x: Double, d: Int) = if (x.isFinite()) String.format(Locale.US, "%.${d}f", x) else "null"
fun q(s: String?) = if (s == null) "null" else "\"" + s.replace("\\", "").replace("\"", "'").replace("\n", " ") + "\""
val gribs = java.util.concurrent.ConcurrentHashMap<String, WindGrid>()
fun grib(f: String): WindGrid = synchronized(gribs) { gribs.getOrPut(f) { WindGrid.from(GribReader.read(File(f).readBytes())) ?: error("GRIB senza vento") } }

fun rotta(f: List<String>, coast: CoastIndex) {
    val w = grib(f[2]); val t0 = f[5].toLong() * 1000; val fatte = f[6].toInt(); val da = LatLon(f[3].toDouble(), f[4].toDouble())
    val polar = (PolarParser.parse(File(f[1]).readText(), File(f[1]).name) as BoatFile.PolarFile).polar
    val r = Pathway.route(w, BoatModel(polar, RouteParams(stepMin = 30.0, efficiency = 0.95)), coast, da, VIA.drop(fatte), FINE, t0)
    val terra = coast.onLand(da.lat, da.lon)
    File(f[7]).writeText("{\"id\":${q(f[0])},\"corsa\":${w.refTimeMs / 1000},\"grib_fine\":${w.endMs / 1000},\"da\":[${t0 / 1000},${n(da.lat, 5)},${n(da.lon, 5)}],\"boe_fatte\":$fatte," +
        "\"arriva\":${r.arrived},\"messaggio\":${q(r.message ?: if (terra) "partenza a terra sulla costa del calcolo" else null)},\"eta\":${if (r.arrived) r.points.last().timeMs / 1000 else "null"}," +
        "\"miglia\":${n(r.stats?.distanceNm ?: Double.NaN, 1)},\"boe\":[${r.markTimesMs.joinToString(",") { if (it == Long.MIN_VALUE) "null" else (it / 1000).toString() }}]," +
        "\"punti\":[${r.points.joinToString(",") { "[${it.timeMs / 1000},${n(it.lat, 4)},${n(it.lon, 4)},${n(it.twaDeg, 0)},${n(it.twsKn, 1)},${n(it.speedKn, 1)}]" }}]}")
}

fun vento(f: List<String>) {
    val w = grib(f[1]); val passo = 0.5; val righe = ArrayList<String>(); val ore = ArrayList<Long>()
    var t = w.startMs
    while (t <= w.endMs) {
        val sb = StringBuilder("[")
        for (i in 0..28) for (j in 0..28) {
            val x = w.wind(-46.0 + i * passo, 144.0 + j * passo, t)
            if (sb.length > 1) sb.append(',')
            sb.append(if (x == null) "null,null" else "${Math.round(x.twdDeg)},${Math.round(x.twsKn)}")
        }
        righe.add(sb.append("]").toString()); ore.add(t / 1000); t += 3 * 3_600_000L
    }
    File(f[2]).writeText("{\"corsa\":${w.refTimeMs / 1000},\"lat0\":-46,\"lon0\":144,\"passo\":$passo,\"nlat\":29,\"nlon\":29,\"ore\":[${ore.joinToString(",")}],\"dir_forza\":[${righe.joinToString(",")}]}")
}

fun main(a: Array<String>) {
    val coast = CoastIndex(MapPack.read(File(a[1]).inputStream()).levels[0])
    val pool = Executors.newFixedThreadPool(2)
    var male = 0
    File(a[0]).readLines().filter { it.isNotBlank() }.map { it.split('\t') }.map { f ->
        pool.submit { try { if (f[0] == "vento") vento(f) else rotta(f, coast) } catch (e: Throwable) { println("${f[0]}: non riuscito (${e.javaClass.simpleName})"); synchronized(pool) { male++ } } }
    }.forEach { it.get() }
    pool.shutdown(); if (male > 0) System.exit(3)
}
