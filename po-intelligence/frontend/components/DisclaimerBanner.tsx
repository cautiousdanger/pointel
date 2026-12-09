import { AlertTriangle } from "lucide-react";

type DisclaimerBannerProps = {
  text: string;
  currencyNote?: string;
};

export function DisclaimerBanner({ text, currencyNote }: DisclaimerBannerProps) {
  return (
    <div
      role="note"
      className="border border-amber-300 bg-amber-50/90 px-4 py-3 text-sm text-amber-950"
    >
      <div className="flex gap-2">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-800" aria-hidden />
        <div>
          <p className="font-medium">Eligibility &amp; evidence disclaimer</p>
          <p className="mt-1 leading-relaxed">{text}</p>
          {currencyNote ? (
            <p className="mt-2 text-xs text-amber-900/90">{currencyNote}</p>
          ) : null}
        </div>
      </div>
    </div>
  );
}