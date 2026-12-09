// SRS-A-004 (decision 223): the owner's street questions. "unknown" is "Not sure".
// `says` is how the answer reads on the house page and in renters' checks.

export type Fact = "road" | "car_access" | "transport_stop" | "market" | "water_source" | "power" | "prepaid_meter" | "street_flooding";

export const QUESTIONS: readonly { fact: Fact; question: string; topic: string; icon: string; options: readonly (readonly [string, string, string])[] }[] = [
  { fact: "road", question: "Road to the house", topic: "Road", icon: "🛣️", options: [["tarred_good", "Tarred and good", "Tarred and good"], ["tarred_bad", "Tarred but bad", "Tarred but in bad shape"], ["untarred", "Not tarred", "Not tarred"]] },
  { fact: "car_access", question: "Can a car reach the gate all year?", topic: "Car access", icon: "🚗", options: [["all_year", "Yes", "A car reaches the gate all year"], ["dry_season", "Not in rainy season", "A car cannot reach the gate in rainy season"], ["no", "No", "A car cannot reach the gate"]] },
  { fact: "transport_stop", question: "Bus or keke stop", topic: "Bus or keke", icon: "🚌", options: [["on_street", "On this street", "Stop on this street"], ["short_walk", "Short walk", "Stop a short walk away"], ["far", "Far", "Stop is far"]] },
  { fact: "market", question: "Market or shops", topic: "Market", icon: "🛒", options: [["short_walk", "Short walk", "A short walk away"], ["far", "Far", "Far"]] },
  { fact: "water_source", question: "Where the house gets water", topic: "Water", icon: "💧", options: [["borehole", "Borehole", "Borehole"], ["well", "Well", "Well"], ["public_tap", "Public tap", "Public tap"], ["vendor", "Water vendor", "Bought from water vendors"], ["none", "No regular supply", "No regular supply"]] },
  { fact: "power", question: "Electricity", topic: "Electricity", icon: "⚡", options: [["mostly_on", "Mostly on", "Mostly on"], ["on_and_off", "On and off", "On and off"], ["mostly_off", "Mostly off", "Mostly off"]] },
  { fact: "prepaid_meter", question: "Prepaid meter", topic: "Prepaid meter", icon: "🔌", options: [["yes", "Yes", "Yes"], ["no", "No", "No"]] },
  { fact: "street_flooding", question: "Rainy season: does water collect on the street?", topic: "Rainy season", icon: "🌧️", options: [["often", "Often", "Water often collects on the street"], ["sometimes", "Sometimes", "Water sometimes collects on the street"], ["not_seen", "I have not seen it", "The owner has not seen water collect on the street"]] },
];

export const FACTS = QUESTIONS.map((item) => item.fact);

export function says(fact: Fact, answer: string): string {
  return QUESTIONS.find((item) => item.fact === fact)?.options.find(([value]) => value === answer)?.[2] ?? answer;
}

export const NOT_CHECKED = "DWELLGROUND has not checked these.";
export const FLOOD_NOTE = "No report of flooding does not mean flood-free.";
