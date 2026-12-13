import React, { useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import { PublicFooter } from "../components/PublicFooter";
import { PublicHeader } from "../components/PublicHeader";
import { SectionHead } from "../components/Sections";
import { useApiResource } from "../components/StatusViews";

const PHOTOS = [
  ["Hospital at dusk", "Schoen Klinik Hamburg Nacht", "Hamburger70", "CC BY 3.0", "https://commons.wikimedia.org/wiki/File:Schoen_Klinik_Hamburg_Nacht.jpg", "cropped. It shows a hospital in Hamburg and stands for hospitals in general."],
  ["Stethoscope", "Doctors stethoscope 1", "Stethoscopes", "CC BY-SA 3.0", "https://commons.wikimedia.org/wiki/File:Doctors_stethoscope_1.jpg", "cropped and coloured blue. The changed picture has the same licence."],
];

function Part({ id, title, children }) {
  return (
    <section id={id} className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical sm:p-7">
      <h2 className="text-lg font-bold">{title}</h2>
      <div className="mt-3 space-y-3 text-sm leading-relaxed text-sc-muted [&_a]:font-medium [&_a]:text-sc-primary [&_a]:underline [&_li]:ml-5 [&_li]:list-disc [&_strong]:text-sc-text [&_ul]:space-y-1.5">{children}</div>
    </section>
  );
}

const Out = ({ href, children }) => (
  <a href={href} target="_blank" rel="noreferrer">
    {children}
  </a>
);

/** About, contact, privacy, terms and credits: short, and only what is true for this project. */
export function AboutPage() {
  const { hash, key } = useLocation();
  const directory = useApiResource("/maps/directory", { select: (r) => (r.imported ? r : null) });
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView();
    else window.scrollTo(0, 0);
  }, [hash, key]);
  return (
    <div className="sc-page flex min-h-screen flex-col text-sc-text">
      <PublicHeader />
      <main className="mx-auto w-full max-w-4xl flex-1 space-y-5 px-4 py-8 sm:px-6">
        <SectionHead as="h1" eyebrow="SMARTCARE" title="About" accent="This Project" text="One platform for patients, doctors, hospitals, labs, pharmacies and ambulance drivers." />

        <Part id="about" title="What SMARTCARE is">
          <p>SMARTCARE is a student project of Sapthagiri NPS University, Bengaluru. It shows how finding a hospital, booking a visit, following an ambulance and keeping health records can work in one place.</p>
          <ul>
            <li>
              <strong>Real:</strong> the hospitals, clinics, labs and pharmacies around the university, collected from public sources, and the accounts, bookings and records people create here.
            </li>
            <li>
              <strong>Simulated:</strong> everything marked DEMO, for example the moving ambulances AMB001 to AMB020, the demo hospitals and the demo doctors. Payments run in test mode, so no money is taken.
            </li>
          </ul>
        </Part>

        <Part id="contact" title="Contact">
          <p>
            <strong>In an emergency</strong> call <a href="tel:112">112</a> (all emergencies) or <a href="tel:108">108</a> (ambulance). Do not use this website for that.
          </p>
          <p>The project has no public phone line or e-mail address yet. Questions reach the team through the university. Hospitals can correct their own entry after they <Link to="/register?role=hospital_admin">create an account</Link>.</p>
        </Part>

        <Part id="privacy" title="Privacy">
          <ul>
            <li>
              <strong>What is stored:</strong> what you enter in your account, for example your name, contact details, bookings and health records. Please use invented data when you only want to try the project.
            </li>
            <li>
              <strong>How it is protected:</strong> passwords are kept only as a hash, health files are encrypted, and a doctor sees a record only after you share it. You can stop sharing at any time.
            </li>
            <li>
              <strong>Where it is stored:</strong> the server (Render) and the database (Neon) are in Singapore. The website is delivered by Vercel.
            </li>
            <li>
              <strong>Your position</strong> is used only when you allow it in the browser, to work out distances and to show a booking on the map.
            </li>
            <li>
              <strong>Other services:</strong> map pictures come from OpenStreetMap and the fonts from Google, so these see your internet address. SMARTCARE uses no advertising and no tracking cookies.
            </li>
            <li>
              <strong>Deleting an account</strong> is not possible on the website yet; it has to be done by the project team.
            </li>
          </ul>
        </Part>

        <Part id="terms" title="Terms of use">
          <ul>
            <li>SMARTCARE is a prototype for teaching. It is not an emergency service, not a medical device and not a replacement for a doctor.</li>
            <li>It never sends an ambulance or the police by itself. Booking a demo ambulance sends nobody.</li>
            <li>Answers of the AI assistant can be wrong. Ask a doctor before you act on them.</li>
            <li>Details of hospitals can be out of date. Call before you travel.</li>
            <li>The website runs on free servers. It can be slow to start, and it can stop at any time.</li>
            <li>Use your own data only, and no data of other patients.</li>
          </ul>
        </Part>

        <Part id="credits" title="Sources and photo credits">
          <p>
            <strong>Places and maps:</strong> © <Out href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</Out>
            {(directory.data?.attribution || [])
              .filter((a) => !/openstreetmap/i.test(a.name))
              .map((a) => (
                <React.Fragment key={a.url}>
                  , <Out href={a.url}>{a.name}</Out>
                </React.Fragment>
              ))}
            {directory.data?.checked_at && `. Checked on ${new Date(directory.data.checked_at).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}`}.
          </p>
          <ul>
            {PHOTOS.map(([what, title, author, licence, url, note]) => (
              <li key={title}>
                <strong>{what}:</strong> <Out href={url}>{title}</Out> by {author}, {licence}, {note}
              </li>
            ))}
            <li>The doctors on the home page are drawings. They do not show real people.</li>
          </ul>
        </Part>
      </main>
      <PublicFooter />
    </div>
  );
}
