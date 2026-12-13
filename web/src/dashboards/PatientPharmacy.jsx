import React, { useState } from "react";
import { Search, ShoppingCart } from "lucide-react";
import { Card, DemoTag, Field, StatusPill, Timeline, formatWhen, inputClass, plainButton, primaryButton, rupees, useAction, words } from "../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../components/StatusViews";
import { apiFetch } from "../services/api";

/** Patient: search medicines, place DEMO orders (with a prescription where one is needed), follow them. */
export function PatientPharmacy() {
  const [form, setForm] = useState({ q: "", city: "", stock: true });
  const [search, setSearch] = useState("?in_stock=1");
  const [cart, setCart] = useState([]); // [{ medicine, quantity }], one pharmacy at a time
  const found = useApiResource(`/pharmacies/medicines${search}`);
  const orders = useApiResource("/pharmacies/orders", { select: (r) => r.orders || [] });
  const { busy, message, setMessage, run } = useAction(orders.reload);
  const rows = found.data?.medicines || [];

  const submit = (e) => {
    e.preventDefault();
    const params = new URLSearchParams();
    if (form.q.trim()) params.set("q", form.q.trim());
    if (form.city.trim()) params.set("city", form.city.trim());
    if (form.stock) params.set("in_stock", "1");
    setSearch(params.toString() ? `?${params}` : "");
  };
  const add = (medicine) => {
    if (cart.length && cart[0].medicine.pharmacy_id !== medicine.pharmacy_id) {
      setMessage({ type: "error", text: "One order goes to one pharmacy. Empty the basket first to order from another one." });
      return;
    }
    setMessage(null);
    if (!cart.some((c) => c.medicine.id === medicine.id)) setCart([...cart, { medicine, quantity: 1 }]);
  };

  return (
    <div className="space-y-5">
      {found.data?.order_notice && <p className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs font-semibold text-sc-warning">{found.data.order_notice}</p>}
      <ActionMessage message={message} onClose={() => setMessage(null)} />

      <div className="grid items-start gap-5 lg:grid-cols-[1fr_340px]">
        <Card title="Find a medicine">
          <form onSubmit={submit} className="grid items-end gap-3 text-xs sm:grid-cols-[2fr_1fr_auto_auto]">
            <Field label="Medicine or ingredient">
              <input value={form.q} maxLength={100} onChange={(e) => setForm({ ...form, q: e.target.value })} className={inputClass} />
            </Field>
            <Field label="City">
              <input value={form.city} maxLength={80} onChange={(e) => setForm({ ...form, city: e.target.value })} className={inputClass} />
            </Field>
            <label className="flex items-center gap-2 py-2">
              <input type="checkbox" checked={form.stock} onChange={(e) => setForm({ ...form, stock: e.target.checked })} /> In stock only
            </label>
            <button type="submit" className={`${primaryButton} inline-flex items-center justify-center gap-1.5`}>
              <Search className="h-3.5 w-3.5" /> Search
            </button>
          </form>
          <div className="mt-4">
            <SectionState loading={found.loading && !found.data} error={found.error} onRetry={found.reload} isEmpty={rows.length === 0} emptyText="No medicines match. You can ask a pharmacy below.">
              <ul className="space-y-2">
                {rows.map((m) => {
                  const inCart = cart.some((c) => c.medicine.id === m.id);
                  return (
                    <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-sc-border bg-sc-elevated p-3 text-xs">
                      <div className="min-w-0">
                        <p className="text-sm font-bold">
                          {m.name} {m.strength}
                        </p>
                        <p className="text-sc-muted">
                          {m.generic_name}, {words(m.form)}
                          {m.pack_size ? `, ${m.pack_size}` : ""}, {m.pharmacy_name}
                        </p>
                        <div className="mt-1 flex flex-wrap items-center gap-2">
                          <StatusPill status={m.availability} />
                          {m.prescription_required && <span className="rounded-full bg-red-500/10 px-2 py-0.5 text-[11px] font-bold text-sc-danger">Prescription needed</span>}
                          <DemoTag show={m.is_simulated} />
                        </div>
                      </div>
                      <div className="flex items-center gap-3">
                        <span className="text-sm font-extrabold tabular-nums">{rupees(m.price_inr)}</span>
                        <button type="button" disabled={m.availability === "out_of_stock" || inCart} onClick={() => add(m)} className={primaryButton}>
                          {inCart ? "In basket" : "Add"}
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </SectionState>
          </div>
          {found.data?.prescription_note && <p className="mt-3 text-[12px] text-sc-muted">{found.data.prescription_note}</p>}
        </Card>
        <Basket cart={cart} setCart={setCart} busy={busy} run={run} />
      </div>

      <Card title="My demo orders">
        <SectionState loading={orders.loading && !orders.data} error={orders.error} onRetry={orders.reload} isEmpty={(orders.data || []).length === 0} emptyText="No orders yet.">
          <div className="space-y-3">
            {(orders.data || []).map((o) => (
              <article key={o.id} className="rounded-xl border border-sc-border bg-sc-elevated p-4 text-xs">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-bold">{o.pharmacy_name}</p>
                    <p className="text-sc-muted">
                      {formatWhen(o.created_at)}, {o.fulfilment === "demo_delivery" ? "demo delivery" : "pick-up"}, {rupees(o.total_inr)}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <DemoTag show />
                    {o.prescription_status !== "not_required" && <StatusPill status={o.prescription_status} label={`Prescription: ${words(o.prescription_status).toLowerCase()}`} />}
                    <StatusPill status={o.status} />
                  </div>
                </div>
                <p className="mt-2">{o.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}</p>
                {o.status_reason && <p className="mt-2 text-sc-danger">Reason: {o.status_reason}</p>}
                {o.can_cancel && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => window.confirm("Cancel this demo order?") && run(() => apiFetch(`/pharmacies/orders/${o.id}/cancel`, { method: "PATCH" }), "Order cancelled.")}
                    className={`${plainButton} mt-2 text-sc-danger`}
                  >
                    Cancel order
                  </button>
                )}
                <details className="mt-2">
                  <summary className="cursor-pointer text-[12px] font-semibold text-sc-muted">History</summary>
                  <Timeline entries={o.timeline} />
                </details>
              </article>
            ))}
          </div>
        </SectionState>
      </Card>
      <Enquiries />
    </div>
  );
}

function Basket({ cart, setCart, busy, run }) {
  const needsRx = cart.filter((c) => c.medicine.prescription_required);
  const [fulfilment, setFulfilment] = useState("pickup");
  const [address, setAddress] = useState("");
  const [choice, setChoice] = useState(""); // "rx:<id>" or "rec:<id>"
  const [agree, setAgree] = useState(false);
  const [uploadError, setUploadError] = useState(null);
  const prescriptions = useApiResource("/prescriptions", { select: (r) => r.prescriptions || [] });
  const uploads = useApiResource("/records?category=prescription", { select: (r) => r.records || [] });
  const total = cart.reduce((sum, c) => sum + c.medicine.price_inr * c.quantity, 0);

  const upload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("title", file.name);
    fd.append("category", "prescription");
    setUploadError(null);
    try {
      const res = await apiFetch("/records/upload", { method: "POST", body: fd, timeoutMs: 60000 });
      await uploads.reload();
      setChoice(`rec:${res.record.id}`);
    } catch (err) {
      setUploadError({ type: "error", text: err.message });
    }
  };

  const order = async () => {
    const [kind, id] = choice.split(":");
    const ok = await run(
      () =>
        apiFetch("/pharmacies/orders", {
          method: "POST",
          body: JSON.stringify({
            pharmacy_id: cart[0].medicine.pharmacy_id,
            items: cart.map((c) => ({ medicine_id: c.medicine.id, quantity: c.quantity })),
            fulfilment,
            delivery_address: fulfilment === "demo_delivery" ? address : "",
            ...(needsRx.length ? { share_prescription: agree, [kind === "rx" ? "prescription_id" : "record_id"]: id } : {}),
          }),
        }),
      needsRx.length ? "Demo order placed. The pharmacy checks your prescription first." : "Demo order placed."
    );
    if (ok) {
      setCart([]);
      setChoice("");
      setAgree(false);
    }
  };

  if (cart.length === 0) {
    return (
      <Card title="Basket">
        <p className="flex items-center gap-2 text-xs text-sc-muted">
          <ShoppingCart className="h-4 w-4" /> Your basket is empty.
        </p>
      </Card>
    );
  }
  const ready = (!needsRx.length || (choice && agree)) && (fulfilment === "pickup" || address.trim());
  return (
    <Card title="Basket">
      <div className="space-y-4 text-xs">
        <p className="text-sc-muted">{cart[0].medicine.pharmacy_name}</p>
        <ul className="space-y-2">
          {cart.map((c) => (
            <li key={c.medicine.id} className="flex items-center justify-between gap-2">
              <span className="font-semibold">
                {c.medicine.name} {c.medicine.prescription_required && <span className="text-sc-danger">Rx</span>}
              </span>
              <span className="flex items-center gap-2">
                <input
                  type="number"
                  min="1"
                  max="10"
                  aria-label={`Packs of ${c.medicine.name}`}
                  value={c.quantity}
                  onChange={(e) => {
                    const quantity = Math.min(10, Math.max(1, Math.round(Number(e.target.value)) || 1));
                    setCart(cart.map((x) => (x === c ? { ...c, quantity } : x)));
                  }}
                  className="w-14 rounded-lg border border-sc-border bg-sc-elevated px-2 py-1 text-right"
                />
                <button type="button" aria-label={`Remove ${c.medicine.name}`} onClick={() => setCart(cart.filter((x) => x !== c))} className="font-bold text-sc-danger">
                  ×
                </button>
              </span>
            </li>
          ))}
        </ul>
        <p className="flex justify-between border-t border-sc-border pt-2 text-sm font-bold">
          <span>Total (not charged)</span>
          <span>{rupees(total)}</span>
        </p>
        <Field label="How">
          <select value={fulfilment} onChange={(e) => setFulfilment(e.target.value)} className={inputClass}>
            <option value="pickup">Pick up at the pharmacy</option>
            <option value="demo_delivery">Delivery (demo only, nothing is sent)</option>
          </select>
        </Field>
        {fulfilment === "demo_delivery" && (
          <Field label="Address">
            <input maxLength={300} value={address} onChange={(e) => setAddress(e.target.value)} className={inputClass} />
          </Field>
        )}
        {needsRx.length > 0 && (
          <div className="space-y-2 rounded-xl border border-red-500/30 bg-red-500/5 p-3">
            <p className="font-bold text-sc-danger">Prescription needed for {needsRx.map((c) => c.medicine.name).join(", ")}</p>
            <SectionState loading={prescriptions.loading || uploads.loading} error={prescriptions.error || uploads.error} onRetry={() => { prescriptions.reload(); uploads.reload(); }}>
              <select aria-label="Choose a prescription" value={choice} onChange={(e) => setChoice(e.target.value)} className={inputClass}>
                <option value="">Choose a prescription...</option>
                {(prescriptions.data || []).map((p) => (
                  <option key={p.id} value={`rx:${p.id}`}>
                    {p.doctor_name}, {formatWhen(p.created_at)}: {(p.medications || []).map((m) => m.name || m).join("; ").slice(0, 60)}
                  </option>
                ))}
                {(uploads.data || []).map((r) => (
                  <option key={r.id} value={`rec:${r.id}`}>
                    Uploaded: {r.title}
                  </option>
                ))}
              </select>
            </SectionState>
            <label className={`${plainButton} inline-block cursor-pointer`}>
              Upload a prescription
              <input type="file" accept=".pdf,.png,.jpg,.jpeg" onChange={upload} className="sr-only" />
            </label>
            <ActionMessage message={uploadError} onClose={() => setUploadError(null)} />
            <label className="flex items-start gap-2">
              <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-0.5" />
              <span>This pharmacy may open this prescription until the order is closed.</span>
            </label>
          </div>
        )}
        <button type="button" disabled={busy || !ready} onClick={order} className={`${primaryButton} w-full`}>
          {busy ? "Placing..." : "Place demo order"}
        </button>
      </div>
    </Card>
  );
}

function Enquiries() {
  const pharmacies = useApiResource("/pharmacies", { select: (r) => r.pharmacies || [] });
  const mine = useApiResource("/pharmacies/enquiries", { select: (r) => r.enquiries || [] });
  const { busy, message, setMessage, run } = useAction(mine.reload);
  const [pharmacyId, setPharmacyId] = useState("");
  const [question, setQuestion] = useState("");
  return (
    <Card title="Ask a pharmacy">
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const ok = await run(() => apiFetch("/pharmacies/enquiries", { method: "POST", body: JSON.stringify({ pharmacy_id: pharmacyId, medicine_query: question }) }), "Question sent.");
          if (ok) setQuestion("");
        }}
        className="flex flex-wrap gap-2 text-xs"
      >
        <select required aria-label="Pharmacy" value={pharmacyId} onChange={(e) => setPharmacyId(e.target.value)} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2">
          <option value="">Choose a pharmacy...</option>
          {(pharmacies.data || []).map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <input required maxLength={300} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Do you have ...?" className="min-w-[200px] flex-1 rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
        <button type="submit" disabled={busy} className={primaryButton}>
          Ask
        </button>
      </form>
      <div className="mt-3">
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <SectionState loading={mine.loading && !mine.data} error={mine.error || pharmacies.error} onRetry={() => { mine.reload(); pharmacies.reload(); }} isEmpty={(mine.data || []).length === 0} emptyText="No questions yet.">
          <ul className="space-y-2 text-xs">
            {(mine.data || []).map((q) => (
              <li key={q.id} className="rounded-xl border border-sc-border bg-sc-elevated p-3">
                <div className="flex justify-between gap-2">
                  <p className="font-semibold">{q.medicine_query}</p>
                  <StatusPill status={q.status} label={q.status === "pending_pharmacy_confirmation" ? "Waiting for an answer" : undefined} />
                </div>
                {q.reply && <p className="mt-1">Answer: {q.reply}</p>}
              </li>
            ))}
          </ul>
        </SectionState>
      </div>
    </Card>
  );
}
