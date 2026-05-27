import { Activity, MapPin, PackageSearch, TrendingUp } from "lucide-react";
import { useMemo, useState } from "react";
import { MapContainer, Marker, Popup, TileLayer } from "react-leaflet";
import {
  ForecastResponse,
  NearbyPharmacy,
  SubstituteCandidate,
  getForecast,
  getNearbyPharmacies,
  getSubstitutes,
  login,
  register
} from "./api/client";
import { ResumeMetrics } from "./pages/ResumeMetrics";

const DEFAULT_LOCATION = { latitude: 19.076, longitude: 72.8777, city: "Mumbai" };

export function App() {
  const [medicine, setMedicine] = useState("Dolo650");
  const [latitude, setLatitude] = useState(DEFAULT_LOCATION.latitude);
  const [longitude, setLongitude] = useState(DEFAULT_LOCATION.longitude);
  const [city, setCity] = useState(DEFAULT_LOCATION.city);
  const [pharmacies, setPharmacies] = useState<NearbyPharmacy[]>([]);
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [substitutes, setSubstitutes] = useState<SubstituteCandidate[]>([]);
  const [status, setStatus] = useState("Ready");
  const [email, setEmail] = useState("demo@mediatlas.local");
  const [password, setPassword] = useState("DemoPassword123!");

  const center = useMemo<[number, number]>(() => [latitude, longitude], [latitude, longitude]);

  async function search() {
    setStatus("Searching");
    try {
      const [nearby, demandForecast, substituteResult] = await Promise.all([
        getNearbyPharmacies({ latitude, longitude, radiusKm: 5, medicine }),
        getForecast(medicine, city),
        getSubstitutes(medicine, latitude, longitude)
      ]);
      setPharmacies(nearby);
      setForecast(demandForecast);
      setSubstitutes(substituteResult.substitutes);
      setStatus(`${nearby.length} pharmacies found`);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Request failed");
    }
  }

  async function authenticate() {
    setStatus("Authenticating");
    try {
      await register(email, password).catch(() => undefined);
      await login(email, password);
      setStatus("Authenticated");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Authentication failed");
    }
  }

  return (
    <main className="app-shell">
      <aside className="control-panel">
        <div className="brand-block">
          <Activity size={28} />
          <div>
            <h1>MEDIATLAS</h1>
            <p>Pharmacy intelligence console</p>
          </div>
        </div>

        <label>
          Email
          <input value={email} onChange={(event) => setEmail(event.target.value)} />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        <button className="secondary-action" onClick={authenticate}>
          Authenticate
        </button>
        <label>
          Medicine
          <input value={medicine} onChange={(event) => setMedicine(event.target.value)} />
        </label>
        <label>
          City
          <input value={city} onChange={(event) => setCity(event.target.value)} />
        </label>
        <div className="coordinate-grid">
          <label>
            Latitude
            <input
              type="number"
              value={latitude}
              onChange={(event) => setLatitude(Number(event.target.value))}
            />
          </label>
          <label>
            Longitude
            <input
              type="number"
              value={longitude}
              onChange={(event) => setLongitude(Number(event.target.value))}
            />
          </label>
        </div>
        <button className="primary-action" onClick={search}>
          <PackageSearch size={18} />
          Search stock
        </button>
        <span className="status-pill">{status}</span>
      </aside>

      <section className="map-region">
        <MapContainer center={center} zoom={12} scrollWheelZoom className="map">
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          {pharmacies.map((pharmacy) => (
            <Marker key={pharmacy.id} position={[pharmacy.latitude, pharmacy.longitude]}>
              <Popup>
                <strong>{pharmacy.name}</strong>
                <br />
                {pharmacy.stock ?? "Unknown"} units
                <br />
                {pharmacy.distance_km} km away
              </Popup>
            </Marker>
          ))}
        </MapContainer>
      </section>

      <section className="insights-panel">
        <div className="panel-heading">
          <MapPin size={18} />
          <h2>Nearby stock</h2>
        </div>
        <div className="pharmacy-list">
          {pharmacies.slice(0, 8).map((pharmacy) => (
            <article className="pharmacy-row" key={pharmacy.id}>
              <div>
                <strong>{pharmacy.name}</strong>
                <span>{pharmacy.city} | {pharmacy.distance_km} km</span>
              </div>
              <b>{pharmacy.stock ?? "-"} units</b>
            </article>
          ))}
        </div>

        <div className="panel-heading">
          <TrendingUp size={18} />
          <h2>Demand trend</h2>
        </div>
        <div className="forecast-strip">
          {forecast?.points.slice(0, 7).map((point) => (
            <div className="forecast-cell" key={point.date}>
              <span>{new Date(point.date).toLocaleDateString(undefined, { weekday: "short" })}</span>
              <strong>{Math.round(point.expected_demand)}</strong>
              <small>{Math.round(point.shortage_risk * 100)}% risk</small>
            </div>
          ))}
        </div>

        <div className="panel-heading">
          <PackageSearch size={18} />
          <h2>Substitutes</h2>
        </div>
        <div className="substitute-grid">
          {substitutes.slice(0, 4).map((candidate) => (
            <article className="substitute-card" key={candidate.medicine_name}>
              <strong>{candidate.medicine_name}</strong>
              <span>{candidate.active_ingredient}</span>
              <b>{Math.round(candidate.score * 100)} score</b>
            </article>
          ))}
        </div>
        <ResumeMetrics />
      </section>
    </main>
  );
}
