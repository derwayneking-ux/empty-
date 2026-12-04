import { useEffect, useRef, useState } from "react";
import Globe, { type GlobeInstance } from "globe.gl";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { feature } from "topojson-client";
import countries110 from "world-atlas/countries-110m.json";
import { api, type Health, type Place } from "../api";
import { VoiceBar, loadVoiceMode, saveVoiceMode } from "../components/Voice";
import { say as sayAloud, stopSpeaking } from "../live/voice";
import { parseEarthCommand, type EarthCommand } from "../earth/commands";

const BASE = import.meta.env.BASE_URL;
const QUAKES_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson";
const ISS_URL = "https://api.wheretheiss.at/v1/satellites/25544";
const TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const LABELS = "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}";

interface Quake {
  lat: number;
  lng: number;
  mag: number;
  place: string;
  time: number;
}

type Style = "hologram" | "satellite";

const COUNTRIES = (feature(countries110 as any, (countries110 as any).objects.countries) as any).features;

function quakesNear(quakes: Quake[], p: Place): Quake[] {
  const [s, n, w, e] = p.bbox.length === 4 ? p.bbox : [p.lat - 1, p.lat + 1, p.lon - 1, p.lon + 1];
  const pad = Math.max(2, (n - s) * 0.5);
  return quakes.filter((q) => q.lat >= s - pad && q.lat <= n + pad && q.lng >= w - pad && q.lng <= e + pad);
}

function placeAltitude(p: Place): number {
  if (p.bbox.length !== 4) return 0.5;
  const span = Math.max(Math.abs(p.bbox[1] - p.bbox[0]), Math.abs(p.bbox[3] - p.bbox[2]));
  return Math.min(2.2, Math.max(0.25, span / 25));
}

export function Earth({ health, command, clearCommand }: { health: Health | null; command: string | null; clearCommand: () => void }) {
  const globeEl = useRef<HTMLDivElement>(null);
  const mapEl = useRef<HTMLDivElement>(null);
  const globe = useRef<GlobeInstance | null>(null);
  const pendingTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const markScale = useRef(1); // markers and labels shrink as the camera gets closer
  const map = useRef<L.Map | null>(null);
  const [style, setStyle] = useState<Style>("hologram");
  const [spin, setSpin] = useState(true);
  const [showQuakes, setShowQuakes] = useState(true);
  const [showIss, setShowIss] = useState(false);
  const [quakes, setQuakes] = useState<Quake[]>([]);
  const [iss, setIss] = useState<{ lat: number; lng: number; alt: number } | null>(null);
  const [mapOn, setMapOn] = useState(false);
  const [place, setPlace] = useState<Place | null>(null);
  const [view, setView] = useState({ lat: 20, lng: -40, altitude: 2.2 });
  const [say, setSay] = useState("Say or type: “show me New York”, “satellite view”, “show me earthquakes”.");
  const [text, setText] = useState("");
  const [now, setNow] = useState(new Date());
  const [voiceMode, setVoiceModeState] = useState(loadVoiceMode);
  const [speaking, setSpeaking] = useState(false);
  const setVoiceMode = (v: boolean) => {
    setVoiceModeState(v);
    saveVoiceMode(v);
  };
  const [dataError, setDataError] = useState<string | null>(null);

  // --- create the globe once
  useEffect(() => {
    const el = globeEl.current!;
    const g = new Globe(el, { animateIn: true })
      .backgroundImageUrl(`${BASE}earth/night-sky.png`)
      .showAtmosphere(true)
      .atmosphereColor("#3ab7ff")
      .atmosphereAltitude(0.22)
      .hexPolygonResolution(3)
      .hexPolygonMargin(0.35)
      .hexPolygonUseDots(true)
      .hexPolygonColor(() => "rgba(80, 220, 255, 0.85)")
      .pointLat("lat")
      .pointLng("lng")
      .pointAltitude((d: any) => (d.kind === "iss" ? 0.06 : (0.01 + d.mag * 0.012) * markScale.current))
      .pointRadius((d: any) => (d.kind === "iss" ? 0.9 : (0.25 + d.mag * 0.08) * markScale.current))
      .pointColor((d: any) => (d.kind === "iss" ? "#ffffff" : d.mag >= 5 ? "#ff4d6d" : d.mag >= 4 ? "#ffb347" : "#ffe066"))
      .pointLabel((d: any) => (d.kind === "iss" ? "International Space Station" : `M${d.mag.toFixed(1)} · ${d.place}`))
      .ringLat("lat")
      .ringLng("lng")
      .ringColor(() => (t: number) => `rgba(255,120,90,${1 - t})`)
      .ringMaxRadius((d: any) => 1 + d.mag * 0.6)
      .ringPropagationSpeed(2)
      .ringRepeatPeriod(1400)
      .labelLat("lat")
      .labelLng("lon")
      .labelText((d: any) => d.short)
      .labelSize(1.1)
      .labelDotRadius(0.45)
      .labelColor(() => "#e9fbff")
      .labelResolution(2)
      .width(el.clientWidth)
      .height(el.clientHeight);
    g.pointOfView({ lat: 20, lng: -40, altitude: 2.2 });
    g.controls().autoRotateSpeed = 0.45;
    g.controls().addEventListener("change", () => {
      const pov = g.pointOfView();
      setView({ lat: pov.lat, lng: pov.lng, altitude: pov.altitude });
    });
    globe.current = g;
    const ro = new ResizeObserver(() => g.width(el.clientWidth).height(el.clientHeight));
    ro.observe(el);
    return () => {
      ro.disconnect();
      (g as any)._destructor?.();
      el.innerHTML = "";
      globe.current = null;
    };
  }, []);

  // --- look and feel
  useEffect(() => {
    const g = globe.current;
    if (!g) return;
    const mat = g.globeMaterial() as any;
    if (style === "hologram") {
      g.globeImageUrl(`${BASE}earth/earth-dark.jpg`).bumpImageUrl(null as unknown as string).hexPolygonsData(COUNTRIES);
      mat.color?.set?.("#1b5fb8");
      mat.emissive?.set?.("#062a5e");
      if ("emissiveIntensity" in mat) mat.emissiveIntensity = 0.55;
    } else {
      g.globeImageUrl(`${BASE}earth/earth-blue-marble.jpg`).bumpImageUrl(`${BASE}earth/earth-topology.png`).hexPolygonsData([]);
      mat.color?.set?.("#ffffff");
      mat.emissive?.set?.("#000000");
    }
  }, [style]);

  useEffect(() => {
    const g = globe.current;
    if (g) g.controls().autoRotate = spin && !mapOn;
  }, [spin, mapOn]);

  // --- live data
  useEffect(() => {
    if (!showQuakes) return;
    let alive = true;
    const load = () =>
      fetch(QUAKES_URL)
        .then((r) => r.json())
        .then((j) => {
          if (!alive) return;
          setDataError(null);
          setQuakes(
            (j.features as any[]).map((f) => ({
              lng: f.geometry.coordinates[0],
              lat: f.geometry.coordinates[1],
              mag: f.properties.mag ?? 0,
              place: f.properties.place ?? "",
              time: f.properties.time,
            })),
          );
        })
        .catch(() => alive && setDataError("Live earthquake data needs an internet connection."));
    load();
    const id = setInterval(load, 5 * 60_000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [showQuakes]);

  useEffect(() => {
    if (!showIss) return setIss(null);
    let alive = true;
    const load = () =>
      fetch(ISS_URL)
        .then((r) => r.json())
        .then((j) => alive && setIss({ lat: j.latitude, lng: j.longitude, alt: j.altitude }))
        .catch(() => alive && setDataError("Live space-station position needs an internet connection."));
    load();
    const id = setInterval(load, 5000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [showIss]);

  useEffect(() => {
    const g = globe.current;
    if (!g) return;
    const q = showQuakes ? quakes : [];
    g.pointsData([...q, ...(iss ? [{ ...iss, kind: "iss", mag: 0 }] : [])]);
    g.ringsData(q.filter((x) => x.mag >= 4.5));
    map.current && drawMapQuakes(map.current, q);
  }, [quakes, iss, showQuakes]);

  useEffect(() => {
    globe.current?.labelsData(place ? [{ ...place, short: place.name.split(",")[0] }] : []);
  }, [place]);

  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);

  // --- satellite street-level map
  function ensureMap(): L.Map {
    if (map.current) return map.current;
    const m = L.map(mapEl.current!, { zoomControl: false, attributionControl: true, worldCopyJump: true });
    L.tileLayer(TILES, { maxZoom: 19, attribution: "Imagery © Esri, Maxar, Earthstar Geographics" }).addTo(m);
    L.tileLayer(LABELS, { maxZoom: 19, opacity: 0.9 }).addTo(m);
    L.control.zoom({ position: "bottomright" }).addTo(m);
    map.current = m;
    drawMapQuakes(m, showQuakes ? quakes : []);
    return m;
  }

  function showMap(p: Place) {
    const m = ensureMap();
    setMapOn(true);
    setTimeout(() => {
      m.invalidateSize();
      if (p.bbox.length === 4) m.fitBounds([[p.bbox[0], p.bbox[2]], [p.bbox[1], p.bbox[3]]], { maxZoom: 14 });
      else m.setView([p.lat, p.lon], 12);
    }, 30);
  }

  function scaleMarks(altitude: number) {
    const g = globe.current;
    if (!g) return;
    markScale.current = Math.min(1, Math.max(0.22, altitude / 1.6));
    g.pointRadius(g.pointRadius()).pointAltitude(g.pointAltitude()).labelSize(1.1 * markScale.current).labelDotRadius(0.45 * markScale.current);
  }

  function reply(msg: string) {
    setSay(msg);
    if (voiceMode) {
      setSpeaking(true);
      sayAloud(msg, { fish: !!health?.tts_configured }).catch(() => {}).finally(() => setSpeaking(false));
    }
  }

  async function run(cmd: EarthCommand) {
    const g = globe.current;
    if (!g) return;
    switch (cmd.kind) {
      case "open":
        setMapOn(false);
        scaleMarks(2.2);
        g.pointOfView({ altitude: 2.2 }, 1500);
        return reply("Here is the Earth.");
      case "style":
        setStyle(cmd.style);
        return reply(cmd.style === "satellite" ? "Satellite view." : "Hologram view.");
      case "spin":
        setSpin(cmd.on);
        return reply(cmd.on ? "Spinning." : "Holding still.");
      case "layer":
        if (cmd.layer === "quakes") {
          setShowQuakes(cmd.on);
          return reply(cmd.on ? `Showing ${quakes.length || "live"} earthquakes from the last day.` : "Earthquakes hidden.");
        }
        setShowIss(cmd.on);
        if (cmd.on && iss) g.pointOfView({ lat: iss.lat, lng: iss.lng, altitude: 1.6 }, 1800);
        return reply(cmd.on ? "Tracking the International Space Station live." : "Space station hidden.");
      case "globe":
        setMapOn(false);
        setSpin(true);
        scaleMarks(2.2);
        g.pointOfView({ altitude: 2.2 }, 1800);
        return reply("Back to the whole globe.");
      case "zoom": {
        if (mapOn && map.current) return cmd.dir === "in" ? map.current.zoomIn(2) : map.current.zoomOut(2);
        const pov = g.pointOfView();
        const alt = cmd.dir === "in" ? pov.altitude * 0.45 : pov.altitude * 1.8;
        if (cmd.dir === "in" && alt < 0.2) return showMap({ name: "", lat: pov.lat, lon: pov.lng, bbox: [], kind: "" });
        scaleMarks(Math.min(3.5, alt));
        g.pointOfView({ altitude: Math.min(3.5, alt) }, 1000);
        return;
      }
      case "place": {
        reply(`Finding ${cmd.query}…`);
        let found: Place[];
        try {
          found = await api.geo(cmd.query);
        } catch (e) {
          return reply(`I couldn't search for places: ${(e as Error).message}`);
        }
        if (!found.length) return reply(`I couldn't find “${cmd.query}”.`);
        const p = found[0];
        setPlace(p);
        setSpin(false);
        setMapOn(false);
        const alt = placeAltitude(p);
        scaleMarks(alt);
        g.pointOfView({ lat: p.lat, lng: p.lon, altitude: alt }, 2200);
        const near = quakesNear(quakes, p);
        const short = p.name.split(",").slice(0, 2).join(",");
        reply(near.length && showQuakes ? `${short}. There have been ${near.length} earthquakes in this area in the last day.` : `${short}.`);
        if (alt <= 0.6) setTimeout(() => showMap(p), 2300);
        return;
      }
    }
  }

  async function handle(raw: string) {
    const cmd = parseEarthCommand(raw);
    if (cmd) return run(cmd);
    // Not a map command: treat it as a place name ("New York") so the Earth view is easy to use.
    if (raw.trim().split(/\s+/).length <= 5) return run({ kind: "place", query: raw.trim().replace(/[.!?]+$/, "") });
    reply("That isn't an Earth command. Ask it on the Home page and Atlas will work on it.");
  }

  const handleRef = useRef(handle);
  handleRef.current = handle;
  useEffect(() => {
    if (!command) return;
    clearCommand();
    // Let the globe draw first. Not cancelled when `command` is cleared, only on unmount.
    const t = setTimeout(() => handleRef.current(command), 400);
    pendingTimer.current = t;
  }, [command]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => clearTimeout(pendingTimer.current), []);

  const strongest = [...quakes].sort((a, b) => b.mag - a.mag)[0];
  const utc = now.toISOString().slice(11, 19);
  const chips: { label: string; on: boolean; cmd: EarthCommand }[] = [
    { label: "Hologram", on: style === "hologram", cmd: { kind: "style", style: "hologram" } },
    { label: "Satellite", on: style === "satellite", cmd: { kind: "style", style: "satellite" } },
    { label: "Earthquakes", on: showQuakes, cmd: { kind: "layer", layer: "quakes", on: !showQuakes } },
    { label: "Space station", on: showIss, cmd: { kind: "layer", layer: "iss", on: !showIss } },
    { label: "Spin", on: spin, cmd: { kind: "spin", on: !spin } },
    { label: "Whole globe", on: false, cmd: { kind: "globe" } },
  ];

  return (
    <div className="earth" data-testid="earth">
      <div className="earth-stage">
        <div ref={globeEl} className={`earth-globe ${mapOn ? "hidden" : ""}`} data-testid="globe" />
        <div ref={mapEl} className={`earth-map ${mapOn ? "" : "hidden"}`} />
        <div className="hud hud-tl glass">
          <div className="hud-time">{utc} <span className="muted">UTC</span></div>
          <div className="muted small">{now.toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" })} local</div>
          <div className="hud-coords">
            {view.lat.toFixed(2)}°, {view.lng.toFixed(2)}° · alt {Math.round(view.altitude * 6371).toLocaleString()} km
          </div>
        </div>
        <div className="hud hud-tr glass">
          <div className="hud-place">{place ? place.name.split(",").slice(0, 2).join(",") : "Earth"}</div>
          {showQuakes && quakes.length > 0 && (
            <div className="small">
              <span className="quake-dot" /> {quakes.length} earthquakes, last 24 h
              {strongest && <div className="muted small">Strongest M{strongest.mag.toFixed(1)} · {strongest.place}</div>}
            </div>
          )}
          {iss && <div className="small">ISS {iss.lat.toFixed(1)}°, {iss.lng.toFixed(1)}° · {Math.round(iss.alt)} km up</div>}
          {dataError && <div className="warn-text small">{dataError}</div>}
        </div>
        <div className="hud hud-say glass" data-testid="earth-say">{say}</div>
      </div>
      <div className="earth-controls">
        <div className="chips">
          {chips.map((c) => (
            <button key={c.label} className={`chip ${c.on ? "on" : ""}`} onClick={() => run(c.cmd)}>
              {c.label}
            </button>
          ))}
        </div>
        <form
          className="earth-input glass"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) handle(text);
            setText("");
          }}
        >
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Show me Port of Spain · satellite view · zoom out"
            aria-label="Earth command"
          />
          <button type="submit" className="send" disabled={!text.trim()}>Go</button>
        </form>
        <VoiceBar
          sttReady={!!health?.stt_configured}
          ttsReady={!!health?.tts_configured}
          voiceMode={voiceMode}
          setVoiceMode={setVoiceMode}
          speaking={speaking}
          onBargeIn={() => {
            stopSpeaking();
            setSpeaking(false);
          }}
          onTranscript={handle}
          onListening={() => {}}
        />
      </div>
    </div>
  );
}

let quakeLayer: L.LayerGroup | null = null;
function drawMapQuakes(m: L.Map, quakes: Quake[]) {
  quakeLayer?.remove();
  quakeLayer = L.layerGroup(
    quakes.map((q) =>
      L.circleMarker([q.lat, q.lng], {
        radius: 4 + q.mag * 2,
        color: q.mag >= 5 ? "#ff4d6d" : "#ffb347",
        weight: 2,
        fillOpacity: 0.35,
      }).bindTooltip(`M${q.mag.toFixed(1)} · ${q.place}`),
    ),
  ).addTo(m);
}
