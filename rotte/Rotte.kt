import app.regata.core.*
import java.io.File
import java.util.Locale
import java.util.concurrent.Executors

/* Un lavoro per riga (tabulazioni): id, polare, grib, lat, lon, ora di partenza (s), prime boe già passate, file d'uscita.
   La riga "ideale": ideale, id, polare, elenco dei GRIB (nome=file, separati da virgole), lat, lon, ora, boe già passate, GRIB
   in cui navigarla (o -), corrente (o -), file d'uscita. Dà la rotta più veloce di ogni modello e la rotta ideale su tutti.
   La riga "vento" scrive il campo di vento per la pagina: vento, grib, file d'uscita. */
val S = PassMode.STARBOARD; val P = PassMode.PORT
val VIA = listOf(PathPoint(-33.8295, 151.28033, S, 0.1), PathPoint(-33.837, 151.30233, S, 0.1), PathPoint(-43.25, 148.0, S, 0.3),
    PathPoint(-43.05833, 147.41667, S, 0.1), PathPoint(-42.91333, 147.36667, P, 0.1))
val FINE = LatLon(-42.88667, 147.34167)
fun n(x: Double, d: Int) = if (x.isFinite()) String.format(Locale.US, "%.${d}f", x) else "null"
fun q(s: String?) = if (s == null) "null" else "\"" + s.replace("\\", "").replace("\"", "'").replace("\n", " ") + "\""
val gribs = java.util.concurrent.ConcurrentHashMap<String, WindGrid>()
fun grib(f: String): WindGrid = synchronized(gribs) { gribs.getOrPut(f) { WindGrid.from(GribReader.read(File(f).readBytes())) ?: error("GRIB senza vento") } }

/** I punti, non più fitti di uno ogni 10 minuti (il primo e l'ultimo ci sono sempre). */
fun radi(l: List<RoutePoint>): List<RoutePoint> { val o = ArrayList<RoutePoint>(); for ((i, p) in l.withIndex()) if (o.isEmpty() || i == l.lastIndex || p.timeMs - o.last().timeMs >= 600_000L) o.add(p); return o }
fun punti(l: List<RoutePoint>) = "[" + radi(l).joinToString(",") { "[${it.timeMs / 1000},${n(it.lat, 4)},${n(it.lon, 4)},${n(it.twaDeg, 0)},${n(it.twsKn, 1)},${n(it.speedKn, 1)}]" } + "]"

fun esito(id: String, w: WindGrid, r: RouteResult, t0: Long, da: LatLon, fatte: Int, terra: Boolean) =
    "{\"id\":${q(id)},\"corsa\":${w.refTimeMs / 1000},\"grib_fine\":${w.endMs / 1000},\"da\":[${t0 / 1000},${n(da.lat, 5)},${n(da.lon, 5)}],\"boe_fatte\":$fatte," +
        "\"arriva\":${r.arrived},\"messaggio\":${q(r.message ?: if (terra) "partenza a terra sulla costa del calcolo" else null)},\"eta\":${if (r.arrived) r.points.last().timeMs / 1000 else "null"}," +
        "\"miglia\":${n(r.stats?.distanceNm ?: Double.NaN, 1)},\"boe\":[${r.markTimesMs.joinToString(",") { if (it == Long.MIN_VALUE) "null" else (it / 1000).toString() }}],\"punti\":${punti(r.points)}}"

val PAR = RouteParams(stepMin = 30.0, efficiency = 0.95)

/**
 * Gli orari lungo la rotta ideale, in media tra i modelli. Shift dà i punti con gli orari di un modello solo (quello di peso
 * più alto): qui la stessa rotta si naviga nel vento di ognuno e in ogni punto si fa la media pesata degli orari.
 */
fun orariMedi(way: List<LatLon>, casi: List<Pair<WindGrid, Double>>, model: BoatModel, t0: Long): List<RoutePoint> {
    val cum = DoubleArray(way.size); for (i in 1 until way.size) cum[i] = cum[i - 1] + Geo.distanceNm(way[i - 1], way[i])
    /** Quanto è avanti lungo la rotta un punto: la proiezione sul tratto più vicino, senza tornare indietro. */
    fun avanti(p: LatLon, da: Double): Double {
        var best = 1e9; var s = da
        for (i in 1 until way.size) {
            if (cum[i] < da - 1.0 || cum[i - 1] > da + 40.0) continue
            val k = Math.cos(Math.toRadians(p.lat)); val a = way[i - 1]; val b = way[i]
            val bx = (b.lon - a.lon) * k; val by = b.lat - a.lat; val px = (p.lon - a.lon) * k; val py = p.lat - a.lat
            val f = if (bx * bx + by * by < 1e-14) 0.0 else ((px * bx + py * by) / (bx * bx + by * by)).coerceIn(0.0, 1.0)
            val d = Math.hypot(px - f * bx, py - f * by); if (d < best - 1e-9) { best = d; s = cum[i - 1] + f * (cum[i] - cum[i - 1]) }
        }
        return maxOf(s, da)
    }
    val serie = casi.mapNotNull { (w, peso) ->
        val r = IdealRoute.replay(way, w, model, t0); if (!r.arrived || peso <= 0) return@mapNotNull null
        var s = 0.0; peso to r.points.map { p -> s = avanti(LatLon(p.lat, p.lon), s); Triple(s, p.timeMs, p) }
    }
    if (serie.isEmpty()) return emptyList()
    val tot = serie.sumOf { it.first }; val n = Math.ceil(cum.last() / 1.0).toInt().coerceAtLeast(2); val out = ArrayList<RoutePoint>()
    for (i in 0..n) {
        val s = cum.last() * i / n; var t = 0.0; var tws = 0.0; var v = 0.0; var twa = 0.0
        for ((peso, l) in serie) {
            var k = l.indexOfFirst { it.first >= s }; if (k < 0) k = l.lastIndex
            val b = l[k]; val a = l[maxOf(0, k - 1)]; val f = if (b.first - a.first < 1e-9) 1.0 else (s - a.first) / (b.first - a.first)
            t += peso * (a.second + f * (b.second - a.second) - t0); tws += peso * b.third.twsKn; v += peso * b.third.speedKn; twa += peso * Math.abs(b.third.twaDeg)
        }
        var j = 1; while (j < way.size - 1 && cum[j] < s) j++
        val f = if (cum[j] - cum[j - 1] < 1e-9) 0.0 else (s - cum[j - 1]) / (cum[j] - cum[j - 1]); val a = way[j - 1]; val b = way[j]
        out.add(RoutePoint(a.lat + f * (b.lat - a.lat), a.lon + f * (b.lon - a.lon), t0 + (t / tot).toLong(), Geo.bearing(a, b), twa / tot, tws / tot, v / tot))
    }
    return out
}

/** Come Routing, poi Ideal route, in Shift: un routing per modello, ogni candidata provata nel vento di tutti. */
fun ideale(f: List<String>, coast: CoastIndex) {
    val t0 = f[6].toLong() * 1000; val fatte = f[7].toInt(); val da = LatLon(f[4].toDouble(), f[5].toDouble()); val via = VIA.drop(fatte)
    val polar = (PolarParser.parse(File(f[2]).readText(), File(f[2]).name) as BoatFile.PolarFile).polar
    val cor = corrente(f[9]); val model = BoatModel(polar, PAR, currents = cor); val terra = coast.onLand(da.lat, da.lon)
    val nomi = f[3].split(',').map { it.split('=') }
    val fatti = nomi.map { (nome, file) -> Triple(nome, grib(file), Pathway.route(grib(file), model, coast, da, via, FINE, t0)) }
    val casi = fatti.map { (nome, w, r) -> WindCase(nome, w, null, nome.substringBefore('_'), w.refTimeMs, r, Pathway.direct(w, model, coast, da, via, FINE, t0)) }
    val res = IdealRoute.analyse(casi, polar, PAR, null, cor, coast, null, da, FINE, t0, IdealOptions(simpleCandidates = via.isNotEmpty(), oroWind = false, guard = true, guardMin = true), via = via)
    val sb = StringBuilder("{\"modelli\":{" + fatti.joinToString(",") { (nome, w, r) -> q(nome) + ":" + esito(nome, w, r, t0, da, fatte, terra) } + "}")
    if (res != null && res.idealPoints.size > 1) {
        val c = res.candidates[res.chosen]
        val medi = orariMedi(c.waypoints, res.caseNames.indices.map { j -> grib(nomi.first { it[0] == res.caseNames[j] }[1]) to res.weights[j] }, model, t0).ifEmpty { res.idealPoints }
        val h = res.expectedH(); val a = res.arrivalRangeH()
        sb.append(",\"ideale\":{\"scelta\":${q(c.name)},\"verdetto\":${q(res.verdict.name)},\"titolo\":${q(res.headline)},\"eta\":${if (h.isFinite()) (t0 / 1000 + (h * 3600).toLong()).toString() else "null"}," +
            "\"eta_da\":${a?.let { (t0 / 1000 + (it.first * 3600).toLong()).toString() }},\"eta_a\":${a?.let { (t0 / 1000 + (it.second * 3600).toLong()).toString() }}," +
            "\"nei_modelli\":{${res.caseNames.indices.joinToString(",") { q(res.caseNames[it]) + ":[" + n(res.timesH[res.chosen][it], 2) + "," + n(res.regretH[res.chosen][it], 2) + "," + n(res.weights[it], 3) + "]" }}}," +
            "\"perche\":[${res.why.take(6).joinToString(",") { q(it) }}],\"rischi\":[${res.risks.take(4).joinToString(",") { q(it) }}],\"da\":[${t0 / 1000},${n(da.lat, 5)},${n(da.lon, 5)}],\"boe_fatte\":$fatte,\"punti\":${punti(medi)}}")
        if (f[8] != "-") {
            val w = grib(f[8]); val r = IdealRoute.replay(c.waypoints, w, model, t0, tack = true, coast = coast)
            sb.append(",\"navigata\":" + esito("navigata", w, r, t0, da, fatte, terra))
        }
    }
    File(f[10]).writeText(sb.append("}").toString())
}

val correnti = java.util.concurrent.ConcurrentHashMap<String, CurrentGrid>()
fun corrente(f: String): CurrentGrid? = if (f == "-") null else synchronized(correnti) { correnti.getOrPut(f) { CurrentGrid.from(GribReader.read(File(f).readBytes())) ?: error("GRIB senza corrente") } }

fun rotta(f: List<String>, coast: CoastIndex) {
    val w = grib(f[2]); val t0 = f[5].toLong() * 1000; val fatte = f[6].toInt(); val da = LatLon(f[3].toDouble(), f[4].toDouble())
    val polar = (PolarParser.parse(File(f[1]).readText(), File(f[1]).name) as BoatFile.PolarFile).polar
    val r = Pathway.route(w, BoatModel(polar, PAR), coast, da, VIA.drop(fatte), FINE, t0)
    File(f[7]).writeText(esito(f[0], w, r, t0, da, fatte, coast.onLand(da.lat, da.lon)))
}

/** La corrente per la lettura del vento dalle barche: ogni 3 ore, a mezzo grado, componenti verso est e verso nord in decimi di nodo. */
fun flusso(f: List<String>) {
    val c = corrente(f[1])!!; val r0 = f[3].toLong() * 1000; val ore = (0..48).map { r0 + it * 3 * 3_600_000L }
    val righe = ore.map { t ->
        (0..28).flatMap { i -> (0..28).map { j -> c.current(-46.0 + i * 0.5, 144.0 + j * 0.5, t)?.let { "${Math.round(it.eastKn * 10)},${Math.round(it.northKn * 10)}" } ?: "null,null" } }.joinToString(",", "[", "]")
    }
    File(f[2]).writeText("{\"corsa\":${r0 / 1000},\"lat0\":-46,\"lon0\":144,\"passo\":0.5,\"nlat\":29,\"nlon\":29,\"ore\":[${ore.joinToString(",") { (it / 1000).toString() }}],\"est_nord\":[${righe.joinToString(",")}]}")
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
    val pool = Executors.newFixedThreadPool(Runtime.getRuntime().availableProcessors().coerceIn(2, 4))
    var male = 0
    File(a[0]).readLines().filter { it.isNotBlank() }.map { it.split('\t') }.map { f ->
        pool.submit { try { when (f[0]) { "vento" -> vento(f); "flusso" -> flusso(f); "ideale" -> ideale(f, coast); else -> rotta(f, coast) } } catch (e: Throwable) { println("${f[0]} ${f[1].substringAfterLast('/')}: non riuscito (${e.javaClass.simpleName})"); synchronized(pool) { male++ } } }
    }.forEach { it.get() }
    pool.shutdown(); if (male > 0) System.exit(3)
}
