// Mirrors the backend's allowed values (app/models/visits.py, app/models/dd.py, app/services/visits.py).
export const PURPOSES = ["Seasonal sourcing", "New collection development", "Follow-up selection", "Walk-in enquiry", "Price negotiation", "Other"];
export const INTERESTS = ["Interested", "Not interested", "Need more info"];
export const CHANNELS = ["Phone", "In person", "Email reply", "WhatsApp"];
export const CANCEL_REASONS = ["Customer left without samples", "Duplicate visit", "Entered by mistake", "Customer will return later", "Other"];
export const DD_TYPES = ["Customer visit", "Sample dispatch", "Video call", "Phone call", "Exhibition / trade fair"];
export const DD_CONTACT_TYPES = ["Note", "Call", "Email", "Meeting", "WhatsApp"];
export const BL_CATS: Record<string, string> = { A: "Category A", B: "Category B", C: "Category C" };
export const UNITS = ["pcs", "m", "yd", "kg", "set"];
export const SEASONS = ["", "SS26", "AW26", "SS27", "AW27", "Core"];
