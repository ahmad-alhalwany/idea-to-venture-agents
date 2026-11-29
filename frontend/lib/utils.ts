import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** Map stage to human-readable label + color */
export const STAGE_META: Record<string, { label: string; color: string }> = {
  intake:          { label: "Intake",           color: "bg-gray-100 text-gray-700" },
  evaluation:      { label: "Evaluation",        color: "bg-blue-100 text-blue-700" },
  market_analysis: { label: "Market Analysis",   color: "bg-purple-100 text-purple-700" },
  business_case:   { label: "Business Case",     color: "bg-orange-100 text-orange-700" },
  critic:          { label: "Critic Review",     color: "bg-rose-100 text-rose-700" },
  venture_ready:   { label: "Venture Ready 🚀",  color: "bg-green-100 text-green-700" },
  rejected:        { label: "Rejected",           color: "bg-red-100 text-red-700" },
};
