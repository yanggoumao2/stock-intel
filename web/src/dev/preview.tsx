/** Dev-only: renders the brief panel with fixture data so the layout can be checked without a backend.
 * Open /preview.html?fixture=brief | brief-stale | brief-legacy  (add &guide=1 to show the first-use card). */
import ReactDOM from "react-dom/client";
import { useState } from "react";
import Brief from "../components/Brief";
import AlertForm, { type AlertPreset } from "../components/AlertForm";
import { briefFixture } from "./briefFixture";
import "../styles.css";

const q = new URLSearchParams(location.search);
if (q.get("guide") === "1") localStorage.removeItem("si.guide.brief.v1"); else localStorage.setItem("si.guide.brief.v1", "1");

function App() {
  const [preset, setPreset] = useState<AlertPreset | null>(q.get("alert") === "1" ? { kind: "price_below", threshold: 12.3, label: "近60日最低" } : null);
  return (
    <div className="main" style={{ maxWidth: 1100, margin: "0 auto" }}>
      <div className="page">
        <section className="panel info-panel">
          <div className="tabs"><button className="on">AI 简报</button><button>财务</button><button>资料</button></div>
          <div className="panel-b">
            <Brief symbol="600000.SH" docs={briefFixture(q.get("fixture") ?? "brief")} reload={() => {}} onAlert={setPreset} />
          </div>
        </section>
      </div>
      {preset && <AlertForm symbol="600000.SH" name="示例股份" last={12.93} preset={preset} onClose={() => setPreset(null)} onSaved={() => setPreset(null)} />}
    </div>
  );
}
ReactDOM.createRoot(document.getElementById("root")!).render(<App />);
