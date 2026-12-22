import { Link } from "react-router";
import { useRef } from "react";
import { CookingPot, X } from "lucide-react";
import credits from "../food/credits.json";
import license from "../DM-Sans-LICENSE.txt?url";
export function Mark() {
  return (
    <svg className="mark" viewBox="0 0 32 38" aria-hidden="true">
      <g
        stroke="currentColor"
        strokeWidth="5"
        fill="none"
        strokeLinecap="round"
      >
        <ellipse cx="15" cy="12" rx="10" ry="7.5" />
        <path d="M10 19 Q2 23 11 24 H20 C31 24 27 34 13 34 C0 34 3 26 9 25 M23 7 L28 3" />
      </g>
    </svg>
  );
}
export function Brand() {
  return (
    <Link to="/" className="brand flex items-center gap-2">
      <Mark />
      Twiggy Genie
    </Link>
  );
}
export function Tiffin() {
  return (
    <svg aria-hidden="true" className="tiffin" viewBox="0 0 128 140">
      <g
        fill="none"
        stroke="currentColor"
        strokeWidth="4"
        strokeLinejoin="round"
      >
        <rect x="19" y="28" width="98" height="104" rx="15" />
        <path d="M39 28V17Q39 6 50 6H86Q97 6 97 17V28M19 40Q68 44 117 40M19 69Q68 73 117 69M19 99Q68 103 117 99M19 44H13Q7 44 7 50V58Q7 63 13 63H19M19 76H13Q7 76 7 82V90Q7 95 13 95H19" />
      </g>
    </svg>
  );
}
const photos = import.meta.glob("../food/*.webp", {
  eager: true,
  import: "default",
}) as Record<string, string>;
const families: Record<string, string> = {
  "Mysore Masala Dosa": "dosa",
  "Masala Dosa": "dosa",
  "Chole Bhature": "chole",
  "Pav Bhaji": "pav",
  "Hyderabadi Chicken Biryani": "hyderabadi",
  "Medu Vada": "vada",
  "Gulab Jamun": "gulab",
  "Lemon Rice": "lemon",
  "Rava Upma": "upma",
  "Idli Sambar": "idli",
  Rasmalai: "rasmalai",
  "Bhel Puri": "bhel",
  "Pani Puri": "puri",
};
export function photo(name: string) {
  return photos[
    "../food/" +
      families[name.replace(/ \((Large|Special|Combo|Regular)\)$/, "")] +
      ".webp"
  ];
}
export function Food({ name }: { name: string }) {
  return photo(name) ? (
    <img
      className="food"
      src={photo(name)}
      loading="lazy"
      alt=""
      title="Representative photo"
    />
  ) : (
    <span className="food placeholder">
      <CookingPot aria-hidden />
    </span>
  );
}
export function Credits() {
  const ref = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button className="link" onClick={() => ref.current?.showModal()}>
        Image credits
      </button>
      <dialog ref={ref} aria-label="Image credits">
        <button
          className="float-right"
          aria-label="Close"
          onClick={() => ref.current?.close()}
        >
          <X />
        </button>
        <h2>Image credits</h2>
        <p>
          Representative food photography from Wikimedia Commons. Cropped and
          converted to WebP. Each adaptation retains its linked licence.
        </p>
        {credits.map((c) => (
          <p key={c.title}>
            <a href={c.source}>{c.title}</a> · {c.author} ·{" "}
            <a href={c.url}>{c.lic}</a>
          </p>
        ))}
        <a href={license}>DM Sans font licence</a>
      </dialog>
    </>
  );
}
