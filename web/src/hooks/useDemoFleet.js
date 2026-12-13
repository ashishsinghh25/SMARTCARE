import { useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";
import { apiFetch, getSocketUrl, getToken } from "../services/api";

// The SIMULATED ambulance fleet. Every answer also holds the next seconds of each drive, so the map can
// move the markers smoothly between two answers.

const ASK_EVERY_MS = 3000;
const QUIET_MS = 6000; // no live message for this long: ask over HTTP instead

/**
 * For signed-in people: the server sends the fleet every two seconds over the live connection. When that is
 * not possible (a strict network, a server restart) the same data is asked over HTTP until it works again.
 */
export function useDemoFleet() {
  const [fleet, setFleet] = useState(null);
  const [error, setError] = useState(null);
  const [live, setLive] = useState(false);
  const loadRef = useRef(async () => {});

  useEffect(() => {
    let stopped = false;
    let lastLive = 0;
    const load = async () => {
      try {
        const next = await apiFetch("/demo-fleet");
        if (stopped) return;
        setFleet(next);
        setError(null);
      } catch (e) {
        if (!stopped) setError(e);
      }
    };
    loadRef.current = load;

    const socket = io(getSocketUrl(), { forceNew: true });
    const watch = () => {
      if (!document.hidden && socket.connected) socket.emit("demo_fleet_watch", { token: getToken() });
    };
    socket.on("connect", watch);
    socket.on("demo_fleet", (view) => {
      if (stopped) return;
      lastLive = Date.now();
      setFleet(view);
      setError(null);
      setLive(true);
    });

    const onVisible = () => {
      if (document.hidden) socket.emit("demo_fleet_leave");
      else {
        watch();
        load();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    const timer = setInterval(() => {
      if (document.hidden || Date.now() - lastLive < QUIET_MS) return;
      setLive(false);
      load();
    }, ASK_EVERY_MS);
    load();
    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      socket.disconnect();
    };
  }, []);
  return { fleet, error, live, setFleet, reload: () => loadRef.current() };
}

/** For visitors without an account: the moving vehicles only. Asks only while `active` (the map is on the screen). */
export function usePublicFleet(active) {
  const [fleet, setFleet] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (!active) return undefined;
    let stopped = false;
    let timer = null;
    const load = async () => {
      clearTimeout(timer);
      if (!document.hidden) {
        try {
          const next = await apiFetch("/demo-fleet/public", { auth: false });
          if (stopped) return;
          setFleet(next);
          setError(null);
        } catch (e) {
          if (stopped) return;
          setError(e);
        }
      }
      timer = setTimeout(load, ASK_EVERY_MS);
    };
    load();
    document.addEventListener("visibilitychange", load);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, [active]);
  return { fleet, error };
}
