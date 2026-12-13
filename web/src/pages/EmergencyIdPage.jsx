import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Phone } from "lucide-react";
import { EmergencyDetails } from "../components/EmergencyId";
import { Card, inputClass, primaryButton } from "../components/PartnerUI";
import { PublicFooter } from "../components/PublicFooter";
import { PublicHeader } from "../components/PublicHeader";
import { SectionState } from "../components/StatusViews";
import { useAuth } from "../context/AuthContext";
import { apiFetch } from "../services/api";

/** The code after the "#". A damaged address is passed on as it is, so the server can say "not found". */
function codeFrom(hash) {
  const raw = hash.slice(1);
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

/** Opened by scanning a person's emergency QR code: /emergency#<code>. */
export function EmergencyIdPage() {
  const { user, loading } = useAuth();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const code = codeFrom(hash);
  const [typed, setTyped] = useState("");
  const [card, setCard] = useState(null);
  const [problem, setProblem] = useState(null);
  const asked = useRef(""); // each look-up tells the patient, so never ask twice for one visit

  const open = useCallback(async () => {
    setCard(null);
    setProblem(null);
    if (!code) return;
    try {
      setCard(await apiFetch(`/patients/emergency-id/${user ? "lookup" : "public"}`, { method: "POST", auth: Boolean(user), body: JSON.stringify({ token: code }) }));
    } catch (err) {
      setProblem(err);
    }
  }, [code, user]);

  useEffect(() => {
    const key = `${user?.id || ""}#${code}`;
    if (loading || asked.current === key) return;
    asked.current = key;
    open();
  }, [loading, user, code, open]);

  return (
    <div className="sc-page flex min-h-screen flex-col text-sc-text">
      <PublicHeader />
      <main className="w-full flex-1 mx-auto max-w-2xl space-y-5 px-4 py-6 sm:px-6">
        <h1 className="text-2xl font-extrabold tracking-tight">Emergency ID</h1>
        <a href="tel:112" className="flex items-center gap-4 rounded-2xl bg-sc-danger p-5 text-white">
          <Phone className="h-7 w-7" />
          <span>
            <span className="block text-xl font-bold">Call 112 first</span>
            <span className="text-sm">Free, day and night, for every emergency in India</span>
          </span>
        </a>

        {code && (
          <Card title="Details of this person">
            <SectionState loading={loading || (!card && !problem)} error={problem && problem.code !== "SIGN_IN_REQUIRED" ? problem : null} onRetry={problem?.code === "EMERGENCY_ID_NOT_FOUND" ? undefined : open}>
              {card && <EmergencyDetails card={card} />}
              {problem && (
                <div className="space-y-3 text-sm">
                  <p>This person lets only medical staff open the card. Doctors, hospital staff and ambulance drivers can sign in to see it.</p>
                  <Link to="/login" state={{ from: `/emergency#${encodeURIComponent(code)}` }} className={`inline-block ${primaryButton}`}>
                    Sign in as medical staff
                  </Link>
                </div>
              )}
            </SectionState>
          </Card>
        )}

        <Card title={code ? "Open another code" : "Scan or type the code"}>
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              // A pasted address works as well as the code alone.
              navigate(`/emergency#${encodeURIComponent(typed.trim().split("#").pop())}`);
              setTyped("");
            }}
          >
            <input required value={typed} onChange={(e) => setTyped(e.target.value)} aria-label="Emergency code" placeholder="SC-QR-..." maxLength={200} autoComplete="off" spellCheck={false} className={`${inputClass} mt-0 min-w-[12rem] flex-1 text-sm`} />
            <button type="submit" className={primaryButton}>
              Open
            </button>
          </form>
          <p className="mt-3 text-xs text-sc-muted">Point your phone camera at the QR code and open the link it finds. The person is told each time the card is opened.</p>
        </Card>
      </main>
      <PublicFooter />
    </div>
  );
}
