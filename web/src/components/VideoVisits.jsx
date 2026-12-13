import React, { useCallback, useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";
import { ArrowLeft, CalendarClock, Camera, CameraOff, LogOut, MessageSquare, Mic, MicOff, Phone, PhoneOff, Send, Video } from "lucide-react";
import { apiFetch, getSocketUrl, getToken } from "../services/api";
import { Avatar, DoctorPicture } from "./Avatar";
import { Card, Field, formatWhen, inputClass, plainButton, primaryButton, useAction, visitTime } from "./PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "./StatusViews";

// Online visits for the patient and the doctor: the list, the waiting room and the call itself.
// Picture and sound go directly between the two browsers (WebRTC). The server only introduces them to
// each other, and only while the doctor has the call running.

const LIST_REFRESH_MS = 20000;
const RETRIES = 2;
// Errors after which staying in the room makes no sense.
const CLOSED = new Set(["CONSULTATION_ENDED", "APPOINTMENT_NOT_ACTIVE", "VISIT_OVER", "FORBIDDEN_OWNERSHIP", "DEMO_ORGANISATION_PRIVACY", "VERIFICATION_REQUIRED", "SIGN_IN_REQUIRED"]);

const clock = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false });

function NotConfigured({ video }) {
  if (video?.status !== "NOT_CONFIGURED") return null;
  return (
    <p role="status" className="rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-sc-warning">
      <strong>Video is not fully set up (NOT_CONFIGURED).</strong> {video.note}
    </p>
  );
}

/** role: "patient" | "doctor". visitId: the appointment whose room is open. */
export function VideoVisits({ role, visitId, openVisit, onBook, onPrescribe }) {
  if (visitId) return <Room key={visitId} appointmentId={visitId} role={role} onLeave={() => openVisit("")} onPrescribe={onPrescribe} />;
  return <VisitList role={role} openVisit={openVisit} onBook={onBook} />;
}

function VisitList({ role, openVisit, onBook }) {
  const list = useApiResource("/consultations");
  const { reload } = list;
  useEffect(() => {
    const timer = setInterval(() => document.visibilityState === "visible" && reload(), LIST_REFRESH_MS);
    return () => clearInterval(timer);
  }, [reload]);
  const visits = list.data?.visits || [];
  const history = list.data?.history || [];
  const other = role === "doctor" ? "patient" : "doctor";

  return (
    <div className="space-y-5">
      <NotConfigured video={list.data?.video} />
      <Card
        title="Coming online visits"
        action={
          onBook && (
            <button type="button" onClick={onBook} className={primaryButton}>
              Book an online visit
            </button>
          )
        }
      >
        <SectionState loading={list.loading && !list.data} error={list.data ? null : list.error} onRetry={reload} isEmpty={visits.length === 0} emptyText={role === "doctor" ? "No patient has booked an online visit." : "No online visit is booked. Choose \"Online video\" when you book a doctor."}>
          <ul className="space-y-3">
            {visits.map((v) => {
              const waiting = v.session?.people?.[other] > 0;
              return (
                <li key={v.appointment_id} className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl bg-sc-elevated p-4 text-xs">
                  <DoctorPicture id={other === "doctor" ? v.doctor_id : ""} name={v[`${other}_name`]} className="h-12 w-12 text-sm" />
                  <div className="min-w-[12rem] flex-1">
                    <p className="text-sm font-bold">{v[`${other}_name`] || "Patient"}</p>
                    {role === "patient" && <p className="text-sc-muted">{[v.department, v.hospital_name].filter(Boolean).join(", ")}</p>}
                    <p className="mt-1 flex items-center gap-1.5 font-medium">
                      <CalendarClock className="h-4 w-4 text-sc-primary" /> {visitTime(v)}
                    </p>
                    {waiting && <p className="mt-1 font-semibold text-sc-success">{other === "patient" ? "The patient is in the waiting room" : "Your doctor is in the room"}</p>}
                    {!v.can_enter && <p className="mt-1 text-sc-warning">{v.reason_code === "TOO_EARLY" ? `The waiting room opens at ${clock(v.opens_at)}, 15 minutes before the visit.` : v.reason}</p>}
                    {v.is_demo && <p className="mt-1 text-sc-muted">Demo visit: you can try the room at any time.</p>}
                  </div>
                  <button type="button" disabled={!v.can_enter} onClick={() => openVisit(v.appointment_id)} className={`inline-flex items-center gap-2 ${primaryButton}`}>
                    <Video className="h-4 w-4" /> {role === "doctor" ? "Open the room" : "Enter waiting room"}
                  </button>
                </li>
              );
            })}
          </ul>
        </SectionState>
      </Card>
      <Card title={`Earlier consultations (${history.length})`}>
        {history.length === 0 ? (
          <p className="text-xs text-sc-muted">Finished online visits are listed here.</p>
        ) : (
          <ul className="divide-y divide-sc-border text-xs">
            {history.map((h) => (
              <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0 last:pb-0">
                <span>
                  <span className="block text-sm font-semibold">{h[`${other}_name`] || "Patient"}</span>
                  <span className="text-sc-muted">{formatWhen(h.ended_at || h.created_at)}</span>
                </span>
                <span className="text-sc-muted">{h.minutes ? `${h.minutes} min${h.connected_at ? "" : ", video did not connect"}` : "The call was not started"}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

/** Opens the room of the appointment, then shows it. */
function Room({ appointmentId, role, onLeave, onPrescribe }) {
  const [info, setInfo] = useState(null);
  const [problem, setProblem] = useState(null);
  const load = useCallback(async () => {
    setProblem(null);
    try {
      const made = await apiFetch("/consultations/create", { method: "POST", body: JSON.stringify({ appointment_id: appointmentId }) });
      setInfo(await apiFetch(`/consultations/${made.consultation.id}/join`));
    } catch (err) {
      setProblem(err);
    }
  }, [appointmentId]);
  useEffect(() => {
    load();
  }, [load]);

  if (info) return <Call key={info.consultation.id} first={info} role={role} onLeave={onLeave} onPrescribe={onPrescribe} reopen={load} />;
  return (
    <Card title="Online visit">
      <SectionState loading={!problem} error={problem} onRetry={load} />
      <button type="button" onClick={onLeave} className={`mt-4 inline-flex items-center gap-2 ${plainButton}`}>
        <ArrowLeft className="h-4 w-4" /> Back to my online visits
      </button>
    </Card>
  );
}

const CALL_TEXT = {
  new: "Connecting...",
  connecting: "Connecting...",
  connected: "",
  disconnected: "The connection is unstable. Please wait.",
  failed: "Picture and sound could not connect on this network. Write messages or use the phone.",
  closed: "",
};

/** One direct connection to the other browser. Returns what the screen needs. */
function useCall({ socketRef, room, servers, role, localRef }) {
  const pcRef = useRef(null);
  const callId = useRef("");
  const early = useRef([]); // network addresses that came before the call they belong to
  const tries = useRef(0);
  const [remote, setRemote] = useState(null);
  const [state, setState] = useState("new");

  const hangUp = useCallback(() => {
    if (pcRef.current) {
      pcRef.current.onconnectionstatechange = null;
      pcRef.current.close();
    }
    pcRef.current = null;
    callId.current = "";
    setRemote(null);
    setState("new");
  }, []);

  const send = useCallback((data) => socketRef.current?.emit("webrtc_signal", { room_id: room, call_id: callId.current, ...data }), [room]);

  const makePeer = useCallback(
    (id, onFailed) => {
      hangUp();
      callId.current = id;
      const pc = new RTCPeerConnection({ iceServers: servers });
      pcRef.current = pc;
      const stream = new MediaStream();
      pc.onicecandidate = (e) => e.candidate && send({ type: "candidate", candidate: e.candidate.toJSON() });
      pc.ontrack = (e) => {
        stream.addTrack(e.track);
        const show = () => setRemote(new MediaStream(stream.getTracks()));
        e.track.onmute = show;
        e.track.onunmute = show;
        show();
      };
      pc.onconnectionstatechange = () => {
        setState(pc.connectionState);
        if (pc.connectionState === "connected") {
          tries.current = 0;
          socketRef.current?.emit("webrtc_connected", { room_id: room });
        }
        if (pc.connectionState === "failed") onFailed?.();
      };
      for (const track of localRef.current?.getTracks() || []) pc.addTrack(track, localRef.current);
      return pc;
    },
    [hangUp, room, send, servers]
  );

  /** The doctor's browser always makes the offer, so both sides never call at the same time. */
  const call = useCallback(async () => {
    const pc = makePeer(String(Date.now()), () => {
      if (tries.current < RETRIES) {
        tries.current += 1;
        setTimeout(() => pcRef.current === pc && call(), 1500);
      }
    });
    for (const kind of ["audio", "video"]) {
      if (!localRef.current?.getTracks().some((t) => t.kind === kind)) pc.addTransceiver(kind, { direction: "recvonly" });
    }
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    if (pcRef.current === pc) send({ type: "offer", sdp: offer.sdp });
  }, [makePeer, send]);

  const onSignal = useCallback(
    async (data) => {
      const apply = async (pc, type) => {
        await pc.setRemoteDescription({ type, sdp: data.sdp });
        for (const c of early.current.splice(0)) if (c.id === data.call_id) await pc.addIceCandidate(c.candidate);
      };
      if (data.type === "offer" && role === "patient") {
        const pc = makePeer(data.call_id);
        await apply(pc, "offer");
        const answer = await pc.createAnswer();
        await pc.setLocalDescription(answer);
        if (pcRef.current === pc) send({ type: "answer", sdp: answer.sdp });
      } else if (data.type === "answer" && data.call_id === callId.current && pcRef.current?.signalingState === "have-local-offer") {
        await apply(pcRef.current, "answer");
      } else if (data.type === "candidate" && data.candidate) {
        if (data.call_id === callId.current && pcRef.current?.remoteDescription) await pcRef.current.addIceCandidate(data.candidate);
        else early.current = [...early.current.slice(-99), { id: data.call_id, candidate: data.candidate }];
      }
    },
    [makePeer, role, send]
  );

  useEffect(() => hangUp, [hangUp]);
  return { remote, state, call, hangUp, onSignal };
}

function Elapsed({ since }) {
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((Date.now() - new Date(since).getTime()) / 1000));
  return (
    <span className="tabular-nums">
      {String(Math.floor(seconds / 60)).padStart(2, "0")}:{String(seconds % 60).padStart(2, "0")}
    </span>
  );
}

function Picture({ stream, muted, className, label }) {
  const ref = useRef(null);
  const [blocked, setBlocked] = useState(false);
  useEffect(() => {
    const video = ref.current;
    if (!video || video.srcObject === stream) return;
    video.srcObject = stream;
    if (stream) video.play().then(() => setBlocked(false)).catch((e) => e.name === "NotAllowedError" && setBlocked(true));
  }, [stream]);
  return (
    <>
      <video ref={ref} aria-label={label} autoPlay playsInline muted={muted} className={className} />
      {blocked && (
        <button type="button" onClick={() => ref.current.play().then(() => setBlocked(false))} className="absolute left-1/2 top-1/2 z-10 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white px-4 py-3 text-sm font-semibold text-slate-900">
          Turn on the sound
        </button>
      )}
    </>
  );
}

const roundButton = "flex h-12 w-12 items-center justify-center rounded-full disabled:opacity-50";

function Call({ first, role, onLeave, onPrescribe, reopen }) {
  const [info, setInfo] = useState(first);
  const cons = info.consultation;
  const visit = info.visit;
  const room = cons.room_id;
  const other = role === "doctor" ? "patient" : "doctor";
  const otherName = visit[`${other}_name`] || "Patient";

  const socketRef = useRef(null);
  const localRef = useRef(null);
  const [local, setLocal] = useState(null);
  const [mic, setMic] = useState(true);
  const [camera, setCamera] = useState(true);
  const [mediaProblem, setMediaProblem] = useState("");
  const [live, setLive] = useState({ status: cons.status, people: cons.people, started_at: cons.started_at });
  const [online, setOnline] = useState(false);
  const [over, setOver] = useState(null);
  const [messages, setMessages] = useState([]);
  const { busy, message, setMessage, run } = useAction();
  const { remote, state, call, hangUp, onSignal } = useCall({ socketRef, room, servers: first.ice_servers, role, localRef });

  const refresh = useCallback(() => apiFetch(`/consultations/${cons.id}/join`).then(setInfo).catch(() => {}), [cons.id]);

  // The connection to the room. It joins again by itself after a short network break.
  useEffect(() => {
    const socket = io(getSocketUrl(), { forceNew: true });
    socketRef.current = socket;
    const join = () => socket.emit("webrtc_join", { room_id: room, token: getToken() });
    const mine = (fn) => (data) => (!data?.room_id || data.room_id === room) && fn(data);
    socket.on("connect", join);
    socket.on("disconnect", () => setOnline(false));
    socket.on("consultation_joined", mine(() => setOnline(true)));
    socket.on("consultation_state", mine((s) => {
      setLive(s);
      refresh();
    }));
    socket.on("consultation_ended", mine((d) => setOver(d.by === role ? "you" : d.by)));
    socket.on("consultation_replaced", mine(() => setOver("window")));
    socket.on("consultation_message", mine((m) => setMessages((list) => [...list, m])));
    socket.on("webrtc_signal", mine((d) => onSignal(d).catch(() => setMessage({ type: "error", text: "The call could not be connected. Please try again." }))));
    socket.on("webrtc_error", (e) => {
      if (CLOSED.has(e.error_code)) setOver(e.error);
      else if (e.error_code !== "NOT_STARTED" && e.error_code !== "JOIN_FIRST") setMessage({ type: "error", text: e.error });
    });
    return () => {
      socket.emit("webrtc_leave", { room_id: room });
      socket.disconnect();
      socketRef.current = null;
    };
  }, [room, role, refresh, onSignal]);

  // Camera and microphone go off when this screen closes.
  const stopMedia = useCallback(() => {
    localRef.current?.getTracks().forEach((t) => t.stop());
    localRef.current = null;
    setLocal(null);
  }, []);
  useEffect(() => stopMedia, [stopMedia]);
  useEffect(() => {
    if (over) {
      hangUp();
      stopMedia();
    }
  }, [over, hangUp, stopMedia]);

  const running = live.status === "in_progress";
  const there = live.people?.[other] > 0;

  // The doctor's browser connects whenever the call runs and one of the two has a new connection.
  useEffect(() => {
    if (over || !running) return;
    if (!there) hangUp();
    else if (role === "doctor" && live.people.doctor) call().catch(() => setMessage({ type: "error", text: "The call could not be connected. Please try again." }));
  }, [running, live.people?.patient, live.people?.doctor, over]);

  const startMedia = async () => {
    setMediaProblem("");
    if (!navigator.mediaDevices?.getUserMedia) {
      setMediaProblem("This browser allows camera and microphone only on a secure page (https) or on this computer itself.");
      return;
    }
    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: { width: { ideal: 1280 }, facingMode: "user" } });
    } catch (err) {
      if (err.name === "NotAllowedError") {
        setMediaProblem("The browser blocked camera and microphone. Allow them next to the address bar, then try again.");
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true }); // no camera, or another program uses it
        setMediaProblem("No camera could be used. The other person can hear you.");
      } catch {
        setMediaProblem("No camera or microphone was found. You can still see the other person and write messages.");
        return;
      }
    }
    localRef.current = stream;
    setLocal(stream);
    setMic(true);
    setCamera(true);
    // Announce this connection again, so that a running call is built up with picture and sound.
    socketRef.current?.emit("webrtc_join", { room_id: room, token: getToken() });
  };

  const toggle = (kind, on, set) => {
    localRef.current?.getTracks().filter((t) => t.kind === kind).forEach((t) => (t.enabled = on));
    set(on);
  };

  if (over) {
    const canReopen = role === "doctor" && (over === "you" || over === "patient");
    return (
      <Card title={over === "window" ? "Opened in another window" : "Consultation ended"}>
        <p className="text-sm text-sc-muted">
          {over === "window"
            ? "You opened this visit in another window or on another device. The call goes on there."
            : over === "you"
              ? `You ended the online visit with ${otherName}.`
              : over === "doctor" || over === "patient"
                ? `${otherName} ended the online visit.`
                : over === "appointment"
                  ? "The appointment was completed or cancelled, so the room is closed."
                  : over}
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" onClick={onLeave} className={primaryButton}>
            Back to my online visits
          </button>
          {onPrescribe && over !== "window" && (
            <button type="button" onClick={() => onPrescribe(visit.appointment_id)} className={plainButton}>
              Write a prescription
            </button>
          )}
          {canReopen && (
            <button type="button" onClick={reopen} className={plainButton}>
              Open the room again
            </button>
          )}
          {over === "window" && (
            <button type="button" onClick={() => { setOver(null); socketRef.current?.emit("webrtc_join", { room_id: room, token: getToken() }); }} className={plainButton}>
              Use this window
            </button>
          )}
        </div>
      </Card>
    );
  }

  const remoteVideo = remote?.getVideoTracks().some((t) => !t.muted && t.readyState === "live");
  const headline = !online
    ? "Connecting to the room..."
    : running
      ? there
        ? CALL_TEXT[state]
        : `${otherName} lost the connection. The call goes on when they are back.`
      : role === "doctor"
        ? there
          ? `${otherName} is in the waiting room.`
          : `Waiting for ${otherName}.`
        : there
          ? `${otherName} is here and will start the call.`
          : `You are in the waiting room. ${otherName} starts the call.`;

  return (
    <div className="space-y-4">
      <NotConfigured video={info.video} />
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <div className="grid gap-5 xl:grid-cols-3">
        <section className="space-y-3 xl:col-span-2" aria-label="Video call">
          <div className="relative flex aspect-[3/4] items-center justify-center overflow-hidden rounded-2xl bg-slate-900 text-white sm:aspect-video">
            {remote && <Picture stream={remote} label={`Picture of ${otherName}`} className={`h-full w-full object-contain ${remoteVideo ? "" : "opacity-0"}`} />}
            {!remoteVideo && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 p-6 text-center">
                <Avatar name={otherName} className="h-20 w-20 !bg-white/20 text-2xl !text-white" />
                <p className="text-base font-bold">{otherName}</p>
              </div>
            )}
            {headline && (
              <p role="status" className="absolute inset-x-4 top-4 rounded-xl bg-black/60 px-4 py-2.5 text-center text-sm">
                {headline}
              </p>
            )}
            {running && there && state === "connected" && live.started_at && (
              <p className="absolute left-4 top-4 rounded-full bg-black/60 px-3 py-1 text-xs">
                <Elapsed since={live.started_at} />
              </p>
            )}
            <div className="absolute bottom-4 right-4 flex aspect-video w-32 items-center justify-center overflow-hidden rounded-xl border border-white/30 bg-slate-800 sm:w-48">
              {local?.getVideoTracks().length > 0 && camera ? <Picture stream={local} muted label="Your own picture" className="h-full w-full -scale-x-100 object-cover" /> : <span className="px-2 text-center text-[11px]">{local ? "Your camera is off" : "Camera not switched on"}</span>}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-3">
            {local ? (
              <>
                <button type="button" aria-pressed={!mic} aria-label={mic ? "Mute microphone" : "Switch microphone on"} title={mic ? "Mute microphone" : "Switch microphone on"} onClick={() => toggle("audio", !mic, setMic)} className={`${roundButton} ${mic ? "border border-sc-border bg-sc-surface hover:bg-sc-elevated" : "bg-sc-danger text-white"}`}>
                  {mic ? <Mic className="h-5 w-5" /> : <MicOff className="h-5 w-5" />}
                </button>
                {local.getVideoTracks().length > 0 && (
                  <button type="button" aria-pressed={!camera} aria-label={camera ? "Switch camera off" : "Switch camera on"} title={camera ? "Switch camera off" : "Switch camera on"} onClick={() => toggle("video", !camera, setCamera)} className={`${roundButton} ${camera ? "border border-sc-border bg-sc-surface hover:bg-sc-elevated" : "bg-sc-danger text-white"}`}>
                    {camera ? <Camera className="h-5 w-5" /> : <CameraOff className="h-5 w-5" />}
                  </button>
                )}
              </>
            ) : (
              <button type="button" onClick={startMedia} className="inline-flex h-12 items-center gap-2 rounded-full border border-sc-border px-5 text-sm font-semibold hover:bg-sc-elevated">
                <Camera className="h-5 w-5" /> Switch on camera and microphone
              </button>
            )}
            {role === "doctor" && !running && (
              <button type="button" disabled={busy || !there} onClick={() => run(() => apiFetch(`/consultations/${cons.id}/start`, { method: "POST" }))} className="inline-flex h-12 items-center gap-2 rounded-full bg-sc-primary px-6 text-sm font-semibold text-white hover:bg-sc-primary-hover disabled:opacity-50">
                <Video className="h-5 w-5" /> Start the call
              </button>
            )}
            <button type="button" onClick={onLeave} className="inline-flex h-12 items-center gap-2 rounded-full border border-sc-border px-5 text-sm font-semibold hover:bg-sc-elevated">
              <LogOut className="h-5 w-5" /> Leave
            </button>
            {role === "doctor" && (
              <button
                type="button"
                disabled={busy}
                onClick={() => window.confirm(`End the online visit with ${otherName}? The room closes for both of you.`) && run(() => apiFetch(`/consultations/${cons.id}/end`, { method: "POST" }))}
                className="inline-flex h-12 items-center gap-2 rounded-full bg-sc-danger px-5 text-sm font-semibold text-white disabled:opacity-50"
              >
                <PhoneOff className="h-5 w-5" /> End visit
              </button>
            )}
          </div>
          {mediaProblem && (
            <p role="alert" className="text-center text-xs text-sc-warning">
              {mediaProblem}
            </p>
          )}
          <p className="text-center text-xs text-sc-muted">{info.privacy_notice}</p>
        </section>

        <div className="space-y-5">
          <Messages messages={messages} role={role} otherName={otherName} canWrite={online && there} onSend={(text) => socketRef.current?.emit("consultation_message", { room_id: room, text })} />
          <PhoneFallback role={role} cons={cons} visit={visit} refresh={refresh} />
        </div>
      </div>
    </div>
  );
}

function Messages({ messages, role, otherName, canWrite, onSend }) {
  const [text, setText] = useState("");
  const end = useRef(null);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages.length]);
  return (
    <Card title="Messages">
      <ul aria-live="polite" className="max-h-64 min-h-[5rem] space-y-2 overflow-y-auto text-sm">
        {messages.map((m, i) => (
          <li key={i} className={`w-fit max-w-[85%] break-words rounded-2xl px-3.5 py-2 ${m.from === role ? "ml-auto bg-sc-primary text-white" : "bg-sc-elevated"}`}>
            {m.text}
          </li>
        ))}
        {messages.length === 0 && (
          <li className="flex items-center gap-2 text-xs text-sc-muted">
            <MessageSquare className="h-4 w-4 shrink-0" /> {canWrite ? "Messages are not saved. They are gone when you leave." : `You can write when ${otherName} is in the room.`}
          </li>
        )}
        <li ref={end} />
      </ul>
      <form
        className="mt-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!text.trim()) return;
          onSend(text.trim());
          setText("");
        }}
      >
        <input aria-label="Message" value={text} maxLength={1000} disabled={!canWrite} onChange={(e) => setText(e.target.value)} className={`${inputClass} mt-0 text-sm disabled:opacity-60`} />
        <button type="submit" aria-label="Send" disabled={!canWrite || !text.trim()} className={primaryButton}>
          <Send className="h-4 w-4" />
        </button>
      </form>
    </Card>
  );
}

function PhoneFallback({ role, cons, visit, refresh }) {
  const [phone, setPhone] = useState("");
  const { busy, message, setMessage, run } = useAction(refresh);
  const save = (allowed) => run(() => apiFetch(`/consultations/${cons.id}/callback`, { method: "PUT", body: JSON.stringify({ allowed, phone }) }));
  return (
    <Card title="If the video does not work">
      <div className="space-y-3 text-xs">
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        {role === "doctor" ? (
          cons.callback_phone ? (
            <a href={`tel:${cons.callback_phone}`} className="flex items-center gap-3 rounded-xl bg-sc-elevated p-3 hover:text-sc-primary">
              <Phone className="h-4 w-4 text-sc-success" />
              <span>
                <span className="block text-sm font-semibold">{cons.callback_phone}</span>
                <span className="text-sc-muted">The patient allows a phone call for this visit.</span>
              </span>
            </a>
          ) : (
            <p className="text-sc-muted">The patient has not given a phone number for this visit. Ask for it in the messages.</p>
          )
        ) : cons.callback_phone ? (
          <div className="flex items-center justify-between gap-3 rounded-xl bg-sc-elevated p-3">
            <span>
              The doctor may call you on <strong>{cons.callback_phone}</strong> during this visit.
            </span>
            <button type="button" disabled={busy} onClick={() => save(false)} className={plainButton}>
              Remove
            </button>
          </div>
        ) : (
          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              save(true);
            }}
          >
            <Field label="Let the doctor call you on this number">
              <input type="tel" required maxLength={20} value={phone} onChange={(e) => setPhone(e.target.value)} className={inputClass} />
            </Field>
            <button type="submit" disabled={busy} className={plainButton}>
              Share for this visit
            </button>
            <p className="text-sc-muted">The doctor sees it only until the visit ends.</p>
          </form>
        )}
        {role === "patient" && visit.clinic_phone && (
          <a href={`tel:${visit.clinic_phone}`} className="flex items-center gap-2 font-semibold text-sc-primary hover:underline">
            <Phone className="h-4 w-4" /> Call {visit.hospital_name || "the hospital"}: {visit.clinic_phone}
          </a>
        )}
      </div>
    </Card>
  );
}
