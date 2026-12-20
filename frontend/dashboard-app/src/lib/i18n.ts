export type Language = "en" | "hi";

export const translations = {
  en: {
    liveMap: "Live map", myReports: "My reports", weatherAir: "Weather & air",
    forecast: "Weather forecast", evidence: "Evidence reports", account: "Account",
    settings: "Settings / Help", takePhoto: "Take a photo", gallery: "Choose from gallery",
    addObservation: "Add observation", approximateLocation: "Approximate observation location",
    confirmLocation: "Confirm this is the approximate observation location and approve the privacy-protected image for analysis",
    processing: "Processing observation", imageQuality: "Image quality", relevance: "Environmental relevance",
    preparingPhoto: "Preparing photo…", uploadingPhoto: "Uploading photo…", analyzingObservation: "Analyzing observation…",
    privacy: "Privacy protection", duplicate: "Duplicate detection", authenticity: "Image authenticity",
    ai: "AI classification", pending: "Pending", unavailable: "Unavailable", submitted: "Observation submitted privately",
    bedrockPending: "Bedrock classification temporarily unavailable; report saved.",
    observation: "Environmental observation", viewFull: "View full report", evidencePdf: "Download evidence PDF",
    analysisPending: "Environmental AI analysis pending", pendingShort: "Analysis pending",
    observationSaved: "Saved privately; non-Bedrock evidence checks are available.",
    relevanceDetail: "Environmental relevance", privacyProtection: "Privacy protection",
    duplicateCheck: "Duplicate detection", integrity: "Image integrity", aiClassification: "Environmental AI",
    weatherAtObservation: "Observation-time environment", currentConditions: "Current conditions",
    reportDetails: "Report details", retryAnalysis: "Retry analysis",
  },
  hi: {
    liveMap: "लाइव मानचित्र", myReports: "मेरी रिपोर्टें", weatherAir: "मौसम और वायु",
    forecast: "मौसम पूर्वानुमान", evidence: "साक्ष्य रिपोर्टें", account: "खाता",
    settings: "सेटिंग्स / सहायता", takePhoto: "फोटो लें", gallery: "गैलरी से चुनें",
    addObservation: "अवलोकन जोड़ें", approximateLocation: "अनुमानित अवलोकन स्थान",
    confirmLocation: "पुष्टि करें कि यह अनुमानित अवलोकन स्थान है और विश्लेषण के लिए गोपनीयता-सुरक्षित फोटो को स्वीकृत करें",
    processing: "अवलोकन संसाधित हो रहा है", imageQuality: "छवि गुणवत्ता", relevance: "पर्यावरणीय प्रासंगिकता",
    preparingPhoto: "फोटो तैयार हो रही है…", uploadingPhoto: "फोटो अपलोड हो रही है…", analyzingObservation: "अवलोकन का विश्लेषण हो रहा है…",
    privacy: "गोपनीयता सुरक्षा", duplicate: "डुप्लिकेट पहचान", authenticity: "छवि सत्यता",
    ai: "AI वर्गीकरण", pending: "प्रतीक्षा में", unavailable: "उपलब्ध नहीं", submitted: "अवलोकन निजी रूप से सबमिट हुआ",
    bedrockPending: "Bedrock वर्गीकरण अस्थायी रूप से उपलब्ध नहीं; रिपोर्ट सुरक्षित है.",
    observation: "पर्यावरणीय अवलोकन", viewFull: "पूरी रिपोर्ट देखें", evidencePdf: "साक्ष्य PDF डाउनलोड करें",
    analysisPending: "पर्यावरणीय AI विश्लेषण प्रतीक्षित", pendingShort: "विश्लेषण प्रतीक्षित",
    observationSaved: "निजी रूप से सुरक्षित; Bedrock रहित जाँचें उपलब्ध हैं.",
    relevanceDetail: "पर्यावरणीय प्रासंगिकता", privacyProtection: "गोपनीयता सुरक्षा",
    duplicateCheck: "डुप्लिकेट पहचान", integrity: "छवि अखंडता", aiClassification: "पर्यावरणीय AI",
    weatherAtObservation: "अवलोकन के समय पर्यावरण", currentConditions: "वर्तमान स्थिति",
    reportDetails: "रिपोर्ट विवरण", retryAnalysis: "विश्लेषण पुनः करें",
  },
} as const;

export function savedLanguage(): Language {
  if (typeof window === "undefined") return "en";
  return localStorage.getItem("aero_language") === "hi" ? "hi" : "en";
}
