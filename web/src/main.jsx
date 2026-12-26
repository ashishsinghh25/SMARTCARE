import React from "react";
import ReactDOM from "react-dom/client";
import "leaflet/dist/leaflet.css";
import App from "./App";
import { startInstallSupport } from "./services/installApp";
import "./styles/index.css";

startInstallSupport();

document.getElementById("web-font")?.setAttribute("media", "all");

// After an update of the website an open page still asks for the old files. Load the page again, once.
window.addEventListener("vite:preloadError", (event) => {
  const last = Number(sessionStorage.getItem("smartcare_reloaded_at"));
  if (Date.now() - last < 60000) return;
  sessionStorage.setItem("smartcare_reloaded_at", String(Date.now()));
  event.preventDefault();
  window.location.reload();
});

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
