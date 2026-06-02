import { useCallback, useEffect, useMemo, useRef, useState } from "react";

const API = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8080";

// ── static data ──────────────────────────────────────────────────────────────
const COUNTRIES = [
  "All","United States","United Kingdom","Canada","Australia","Germany",
  "France","Netherlands","Singapore","India","United Arab Emirates",
  "Saudi Arabia","Ireland","Spain","Italy","Sweden","Switzerland","Norway",
  "Denmark","Poland","Portugal","New Zealand","Japan","South Korea","Brazil",
  "Mexico","South Africa","Belgium","Austria","Finland","Czech Republic",
  "Romania","Hungary","Greece","Turkey","Israel","Egypt","Nigeria","Kenya",
  "Pakistan","Bangladesh","Philippines","Malaysia","Thailand","Indonesia",
  "Vietnam","Argentina","Colombia","Chile","Peru",
];

const STATE_ABBR: Record<string,string> = {
  AL:"Alabama",AK:"Alaska",AZ:"Arizona",AR:"Arkansas",CA:"California",
  CO:"Colorado",CT:"Connecticut",DE:"Delaware",FL:"Florida",GA:"Georgia",
  HI:"Hawaii",ID:"Idaho",IL:"Illinois",IN:"Indiana",IA:"Iowa",KS:"Kansas",
  KY:"Kentucky",LA:"Louisiana",ME:"Maine",MD:"Maryland",MA:"Massachusetts",
  MI:"Michigan",MN:"Minnesota",MS:"Mississippi",MO:"Missouri",MT:"Montana",
  NE:"Nebraska",NV:"Nevada",NH:"New Hampshire",NJ:"New Jersey",NM:"New Mexico",
  NY:"New York",NC:"North Carolina",ND:"North Dakota",OH:"Ohio",OK:"Oklahoma",
  OR:"Oregon",PA:"Pennsylvania",RI:"Rhode Island",SC:"South Carolina",
  SD:"South Dakota",TN:"Tennessee",TX:"Texas",UT:"Utah",VT:"Vermont",
  VA:"Virginia",WA:"Washington",WV:"West Virginia",WI:"Wisconsin",WY:"Wyoming",
  DC:"District of Columbia",
};
const STATE_ABBR_SET = new Set(Object.keys(STATE_ABBR));

const SOURCE_COLORS: Record<string,string> = {
  // General boards
  "LinkedIn":"#0077B5","Monster":"#6600cc",
  "Indeed":"#003A9B","Remotive":"#6366f1","RemoteOK":"#16a34a",
  "The Muse":"#ec4899","Himalayas":"#0ea5e9","Arbeitnow":"#f59e0b",
  "WeWorkRemotely":"#1d4ed8","Greenhouse":"#15803d","Lever":"#7c3aed",
  "Dice":"#b45309","ZipRecruiter":"#dc2626","Adzuna":"#0f766e",
  "USAJobs":"#b91c1c","Jobicy":"#db2777","AIjobs.net":"#7c3aed",
  "CareerBuilder":"#1a56db","Glassdoor":"#0caa41","Jooble":"#ff6600",
  "CareerCopilot":"#6366f1",
  // FANG + top-tier
  "Google":"#4285F4","Amazon":"#ff9900","Apple":"#555555",
  "Microsoft":"#00a4ef","Meta":"#0866ff","NVIDIA":"#76b900",
  // AI companies
  "OpenAI":"#10a37f","Anthropic":"#c96442","DeepMind":"#4285F4",
  "Hugging Face":"#ff9d00","Cohere":"#39d353","Mistral AI":"#ff6b35",
  "Scale AI":"#7928ca","Databricks":"#ff3621","Perplexity AI":"#1fb8cd",
  "xAI":"#000000","Stability AI":"#8a2be2","ElevenLabs":"#0a0a0a",
  "Runway":"#1c1c1c","Midjourney":"#2f3136",
};
const AUTO_APPLY_SOURCES = new Set(["Indeed","Greenhouse","Lever"]);

// ── location helpers ──────────────────────────────────────────────────────────
const US_CITIES = new Set([
  "new york","los angeles","chicago","houston","phoenix","philadelphia",
  "san antonio","san diego","dallas","san jose","austin","jacksonville",
  "fort worth","columbus","charlotte","san francisco","indianapolis","seattle",
  "denver","boston","nashville","portland","oklahoma city","las vegas","memphis",
  "atlanta","miami","silicon valley","bay area",
]);
// Unambiguous US-only substrings (no partial-word risk)
const US_EXACT_TERMS = [
  "united states of america","united states","u.s.a.","u.s.a","u.s.","usa",
];
// "america" as a whole word — but NOT "americas", "south america", "latin america", etc.
const AMERICA_WORD_RE = /\bamerica\b(?!s)/i;
// Non-US regional words — if ANY of these appear, location is multi-region / not US-specific
const MULTI_REGION_RE = /\b(europe|asia|africa|israel|uk|india|germany|france|australia|worldwide|global|international|anywhere|latin america|south america|central america|americas)\b/i;
// Standalone "US" — word boundary on both sides, case-insensitive
const US_STANDALONE_RE = /(?:^|[\s,(\[/-])us(?:$|[\s,)\]/.!?-])/i;

/**
 * Returns true ONLY when the location unambiguously refers to the United States.
 * Multi-region strings like "Americas, Europe, Israel" return false.
 */
function isUSLocation(loc: string): boolean {
  if (!loc) return false;
  // Any mention of a non-US region disqualifies immediately
  if (MULTI_REGION_RE.test(loc)) return false;
  const l = loc.toLowerCase();
  if (US_EXACT_TERMS.some(t => l.includes(t))) return true;
  if (AMERICA_WORD_RE.test(loc)) return true;
  if (US_STANDALONE_RE.test(loc)) return true;
  // State abbreviation after a comma: "Austin, TX" / "Remote, CA"
  const stMatch = loc.match(/,\s*([A-Z]{2})\b/);
  if (stMatch && STATE_ABBR_SET.has(stMatch[1])) return true;
  // Well-known US city as first segment
  const firstSeg = l.split(",")[0]?.trim() ?? "";
  if (US_CITIES.has(firstSeg)) return true;
  // Full state name anywhere
  for (const name of Object.values(STATE_ABBR))
    if (l.includes(name.toLowerCase())) return true;
  return false;
}

/**
 * Returns true for genuinely worldwide / no-country remote jobs,
 * INCLUDING multi-region locations like "Americas, Europe, Israel".
 */
function isWorldwideRemote(loc: string): boolean {
  const l = loc.toLowerCase().trim();
  if (!l) return true;
  const EXACT_WORLDWIDE = new Set(["remote","worldwide","anywhere","global","international","work from home","wfh"]);
  if (EXACT_WORLDWIDE.has(l)) return true;
  // Multi-region locations (e.g. "Americas, Europe, Israel") are worldwide, not country-specific
  if (MULTI_REGION_RE.test(loc) && !isUSLocation(loc)) return true;
  // "remote" prefix with no comma and no country hint
  if (l.startsWith("remote") && !l.includes(",") && !isUSLocation(loc) && l.length < 14) return true;
  return false;
}

function extractCountry(location: string): string {
  if (!location) return "Remote";
  const l = location.toLowerCase();

  // ── US check first — covers all acronyms, state abbrs, cities ─────────────
  if (isUSLocation(location)) return "United States";

  // ── Worldwide remote (after US check so "Remote, USA" → United States) ────
  if (isWorldwideRemote(location)) return "Remote";

  // ── Non-US countries ───────────────────────────────────────────────────────
  const CHECKS: [string[],string][] = [
    [["united kingdom","england","london","manchester","birmingham","edinburgh","glasgow","bristol","leeds"],"United Kingdom"],
    [["canada","toronto","vancouver","montreal","calgary","ottawa","edmonton"],"Canada"],
    [["australia","sydney","melbourne","brisbane","perth","adelaide"],"Australia"],
    [["germany","berlin","munich","hamburg","frankfurt","cologne","düsseldorf","stuttgart"],"Germany"],
    [["india","bangalore","bengaluru","mumbai","hyderabad","delhi","chennai","pune","kolkata"],"India"],
    [["singapore"],"Singapore"],
    [["netherlands","amsterdam","rotterdam"],"Netherlands"],
    [["france","paris","lyon","marseille"],"France"],
    [["ireland","dublin","cork"],"Ireland"],
    [["sweden","stockholm","gothenburg"],"Sweden"],
    [["switzerland","zurich","geneva","basel"],"Switzerland"],
    [["norway","oslo"],"Norway"],
    [["denmark","copenhagen"],"Denmark"],
    [["poland","warsaw","krakow"],"Poland"],
    [["brazil","brasil","são paulo","rio de janeiro","florianópolis"],"Brazil"],
    [["mexico","guadalajara","monterrey"],"Mexico"],
    [["saudi arabia","riyadh","jeddah"],"Saudi Arabia"],
    [["united arab emirates","dubai","abu dhabi"],"United Arab Emirates"],
    [["israel","tel aviv"],"Israel"],
    [["spain","madrid","barcelona"],"Spain"],
    [["italy","rome","milan"],"Italy"],
    [["japan","tokyo","osaka"],"Japan"],
    [["south korea","seoul"],"South Korea"],
    [["pakistan","karachi","lahore","islamabad"],"Pakistan"],
    [["philippines","manila"],"Philippines"],
    [["malaysia","kuala lumpur"],"Malaysia"],
  ];
  for (const [terms,country] of CHECKS)
    if (terms.some(t => l.includes(t))) return country;

  const parts = location.split(",");
  if (parts.length >= 2) {
    const last = parts[parts.length-1].trim();
    if (COUNTRIES.includes(last)) return last;
  }
  return "";
}

function extractState(location: string): string {
  const stMatch = location.match(/,\s*([A-Z]{2})\b/);
  if (stMatch && STATE_ABBR[stMatch[1]]) return STATE_ABBR[stMatch[1]];
  for (const name of Object.values(STATE_ABBR))
    if (location.toLowerCase().includes(name.toLowerCase())) return name;
  return "";
}

function normalizeJobType(et: string): string {
  const s = (et||"").toLowerCase();
  if (s.includes("full")) return "Full-time";
  if (s.includes("contract")) return "Contract";
  if (s.includes("part")) return "Part-time";
  if (s.includes("freelance")||s.includes("consult")) return "Freelance";
  if (s.includes("intern")) return "Internship";
  if (s.includes("temp")) return "Temporary";
  if (s) return et.charAt(0).toUpperCase()+et.slice(1).toLowerCase();
  return "Full-time";
}

// ── types ─────────────────────────────────────────────────────────────────────
type JobItem = {
  id:string; title:string; company:string; location:string;
  employment_type:string; source:string; apply_url:string;
  tags:string[]; remote:boolean; description_snippet:string;
  ats_score?:number; relevance?:number;
};
type OptimizeResult = {
  resume_id:string; optimized_resume_id:string;
  original_ats_score:number; optimized_ats_score:number;
  changes_made:string[]; keywords_added:string[]; optimized_text:string;
};
type ApplyStatus  = "idle"|"applying"|"done"|"failed";
type ApplyResult  = { success:boolean; message:string; job_url:string; application_id:string };
type Step         = "upload"|"results"|"optimize"|"apply"|"applications";
type SortKey      = "relevance"|"company"|"title"|"source"|"auto_apply";
type Profile = {
  first_name:string; last_name:string; email:string; phone:string;
  location:string; years_experience:number;
  authorized_to_work:boolean; requires_sponsorship:boolean; confirm_before_submit:boolean;
};

const BLANK_PROFILE: Profile = {
  first_name:"",last_name:"",email:"",phone:"",location:"",years_experience:5,
  authorized_to_work:true,requires_sponsorship:false,confirm_before_submit:true,
};
function loadProfile(): Profile {
  try{const s=localStorage.getItem("cc_profile");return s?{...BLANK_PROFILE,...JSON.parse(s)}:BLANK_PROFILE;}
  catch{return BLANK_PROFILE;}
}
function saveProfile(p:Profile){try{localStorage.setItem("cc_profile",JSON.stringify(p));}catch{}}

type ApplicationRecord = {
  id:string; jobId:string; title:string; company:string; source:string;
  location:string; apply_url:string; status:"applied"|"reviewing"|"interview"|"offer"|"rejected";
  appliedAt:string; notes:string; appNumber:string; salary:string;
};
function appsKey(email?: string): string {
  return email?.trim() ? `cc_apps_${email.trim().toLowerCase()}` : "cc_applications";
}
function loadApplications(email?: string): ApplicationRecord[] {
  try {
    const key = appsKey(email);
    const s = localStorage.getItem(key);
    if (s) return JSON.parse(s);
    // First login with this email — migrate anonymous data if it exists
    if (email) {
      const legacy = localStorage.getItem("cc_applications");
      if (legacy) { localStorage.setItem(key, legacy); return JSON.parse(legacy); }
    }
    return [];
  } catch { return []; }
}
function saveApplications(apps: ApplicationRecord[], email?: string) {
  try { localStorage.setItem(appsKey(email), JSON.stringify(apps)); } catch {}
}

// ── Viewed-job persistence ────────────────────────────────────────────────────
function loadViewedIds(): Set<string> {
  try{const s=localStorage.getItem("cc_viewed");return new Set(s?JSON.parse(s):[]);}
  catch{return new Set();}
}
function saveViewedIds(ids:Set<string>){
  try{localStorage.setItem("cc_viewed",JSON.stringify([...ids]));}catch{}
}

// ── Search preference persistence ─────────────────────────────────────────────
type SearchPrefs = {query:string;country:string;wRemote:boolean;wOnsite:boolean;wHybrid:boolean;hideApplied:boolean};
const PREFS_DEFAULTS: SearchPrefs = {query:"",country:"United States",wRemote:true,wOnsite:true,wHybrid:true,hideApplied:true};
function loadPrefs(): SearchPrefs {
  try{const s=localStorage.getItem("cc_prefs");return s?{...PREFS_DEFAULTS,...JSON.parse(s)}:PREFS_DEFAULTS;}
  catch{return PREFS_DEFAULTS;}
}
function savePrefs(p:SearchPrefs){try{localStorage.setItem("cc_prefs",JSON.stringify(p));}catch{}}

// ── CV session persistence ─────────────────────────────────────────────────────
type CVSession = {resumeId:string;fileName:string;step:Step};
const CV_SESSION_KEY = "cc_cv_session";
function loadCVSession(): CVSession {
  try{const s=localStorage.getItem(CV_SESSION_KEY);return s?JSON.parse(s):{resumeId:"",fileName:"",step:"upload"};}
  catch{return {resumeId:"",fileName:"",step:"upload"};}
}
function saveCVSession(s:CVSession){try{localStorage.setItem(CV_SESSION_KEY,JSON.stringify(s));}catch{}}

// ── Salary extractor from job description ─────────────────────────────────────
function extractSalary(text: string): string {
  if (!text) return "";
  const patterns = [
    /\$[\d,]+\s*[kK]?\s*[-–to]+\s*\$[\d,]+\s*[kK]?(?:\s*(?:per year|\/yr|\/year|annually|pa))?/i,
    /£[\d,]+\s*[kK]?\s*[-–to]+\s*£[\d,]+\s*[kK]?/i,
    /€[\d,]+\s*[kK]?\s*[-–to]+\s*€[\d,]+\s*[kK]?/i,
    /\$[\d,]+\s*[kK](?:\s*(?:per year|\/yr|\/year|annually))?/i,
    /[\d,]+\s*[-–]\s*[\d,]+\s*(?:USD|GBP|EUR|CAD|AUD)\s*(?:per year|\/yr|\/year|annually)?/i,
  ];
  for (const p of patterns) {
    const m = text.match(p);
    if (m) return m[0].trim().replace(/\s+/g, " ");
  }
  return "";
}

// ── Application number generator ──────────────────────────────────────────────
function generateAppNumber(): string {
  const d = new Date();
  const date = `${d.getFullYear()}${String(d.getMonth()+1).padStart(2,"0")}${String(d.getDate()).padStart(2,"0")}`;
  const suffix = Math.random().toString(36).substring(2,8).toUpperCase();
  return `APP-${date}-${suffix}`;
}

const scoreColor = (s:number) => s>=80?"#16a34a":s>=55?"#d97706":"#dc2626";
const STEP_ORDER: Step[] = ["upload","results","optimize","apply","applications"];
const STEP_LABELS: Record<Step,string> = {
  upload:"Upload CV", results:"Job Matches", optimize:"Optimize CV",
  apply:"Auto-Apply", applications:"Applications",
};

function Spinner({size=16}:{size?:number}) {
  return <span style={{display:"inline-block",width:size,height:size,
    border:`${Math.max(2,size/5)}px solid #e5e7eb`,borderTopColor:"#6366f1",
    borderRadius:"50%",animation:"spin .7s linear infinite",verticalAlign:"middle",flexShrink:0}}/>;
}

function supportsAutoApply(job:JobItem): boolean {
  return AUTO_APPLY_SOURCES.has(job.source)
    || job.apply_url.includes("linkedin.com")
    || job.apply_url.includes("indeed.com");
}

// ── SearchSelect ──────────────────────────────────────────────────────────────
function SearchSelect({label,value,options,onChange}:{
  label?:string; value:string; options:string[]; onChange(v:string):void;
}) {
  const [open,setOpen]=useState(false);
  const [q,setQ]=useState("");
  const ref=useRef<HTMLDivElement>(null);
  const filtered=options.filter(o=>o.toLowerCase().includes(q.toLowerCase()));
  useEffect(()=>{
    const h=(e:MouseEvent)=>{if(ref.current&&!ref.current.contains(e.target as Node))setOpen(false);};
    document.addEventListener("mousedown",h);return()=>document.removeEventListener("mousedown",h);
  },[]);
  return (
    <div ref={ref} style={{position:"relative"}}>
      {label&&<label className="fl">{label}</label>}
      <div onClick={()=>{setOpen(o=>!o);setQ("");}}
        style={{padding:"8px 11px",border:"1.5px solid #e2e8f0",borderRadius:8,background:"#f8fafc",
          cursor:"pointer",fontSize:14,display:"flex",justifyContent:"space-between",
          alignItems:"center",userSelect:"none",gap:4}}>
        <span style={{overflow:"hidden",textOverflow:"ellipsis",whiteSpace:"nowrap"}}>{value}</span>
        <span style={{color:"#94a3b8",flexShrink:0}}>▾</span>
      </div>
      {open&&(
        <div style={{position:"absolute",top:"calc(100% + 4px)",left:0,right:0,minWidth:180,
          background:"#fff",border:"1.5px solid #e2e8f0",borderRadius:8,
          boxShadow:"0 8px 24px rgba(0,0,0,.12)",zIndex:300,display:"flex",flexDirection:"column"}}>
          <div style={{padding:"7px 9px",borderBottom:"1px solid #f1f5f9"}}>
            <input autoFocus value={q} onChange={e=>setQ(e.target.value)} placeholder="Search…"
              style={{width:"100%",border:"1.5px solid #e2e8f0",borderRadius:6,
                padding:"5px 9px",fontSize:13,outline:"none"}}/>
          </div>
          <div style={{overflowY:"auto",maxHeight:220}}>
            {filtered.map(o=>(
              <div key={o} onClick={()=>{onChange(o);setOpen(false);}}
                style={{padding:"7px 13px",cursor:"pointer",fontSize:14,
                  background:o===value?"#eef2ff":"transparent",
                  color:o===value?"#4f46e5":"#1e293b",
                  fontWeight:o===value||o==="All"?600:400}}
                onMouseEnter={e=>{e.currentTarget.style.background="#f8fafc";}}
                onMouseLeave={e=>{e.currentTarget.style.background=o===value?"#eef2ff":"transparent";}}>
                {o==="All"?"🌍 All countries":o}
              </div>
            ))}
            {!filtered.length&&<div style={{padding:"10px 13px",color:"#94a3b8",fontSize:13}}>No results</div>}
          </div>
        </div>
      )}
    </div>
  );
}

// ── chip row ──────────────────────────────────────────────────────────────────
type ChipItem = {value:string;label:string;count?:number};
function ChipRow({items,selected,onToggle,color="#6366f1",limit=18,singleSelect=false}:{
  items:ChipItem[]; selected:string[]; onToggle(v:string):void;
  color?:string; limit?:number; singleSelect?:boolean;
}) {
  const [showAll,setShowAll]=useState(false);
  const shown = showAll ? items : items.slice(0,limit);
  return (
    <div style={{display:"flex",gap:5,flexWrap:"wrap",alignItems:"center"}}>
      {shown.map(it=>{
        const on = selected.includes(it.value);
        return (
          <button key={it.value} onClick={()=>onToggle(it.value)}
            style={{padding:"3px 11px",borderRadius:99,fontSize:12,cursor:"pointer",border:"none",
              background: on ? color+"22" : "#f1f5f9",
              color: on ? color : "#475569",
              outline: on ? `1.5px solid ${color}` : "1.5px solid transparent",
              fontWeight: on ? 700 : 400, transition:"all .12s"}}>
            {it.label}{it.count!=null&&<span style={{opacity:.55,marginLeft:3}}>({it.count})</span>}
          </button>
        );
      })}
      {items.length>limit&&(
        <button onClick={()=>setShowAll(s=>!s)}
          style={{padding:"3px 10px",borderRadius:99,fontSize:12,cursor:"pointer",
            border:"1.5px dashed #cbd5e1",background:"transparent",color:"#64748b"}}>
          {showAll?`▴ less`:`+${items.length-limit} more`}
        </button>
      )}
    </div>
  );
}

// ── profile modal ─────────────────────────────────────────────────────────────
function ProfileModal({onSave,onCancel}:{onSave(p:Profile):void;onCancel():void}) {
  const [p,setP]=useState<Profile>(loadProfile());
  const ok=p.first_name.trim()&&p.email.trim()&&p.phone.trim();
  return (
    <div style={{position:"fixed",inset:0,background:"rgba(0,0,0,.45)",zIndex:500,
      display:"flex",alignItems:"center",justifyContent:"center",padding:16}}>
      <div style={{background:"#fff",borderRadius:14,padding:22,width:"100%",maxWidth:440,
        boxShadow:"0 20px 60px rgba(0,0,0,.2)"}}>
        <div style={{display:"flex",alignItems:"center",justifyContent:"space-between",marginBottom:4}}>
          <h2 style={{margin:0}}>Your Profile</h2>
          {p.first_name&&p.email&&(
            <span style={{fontSize:11,color:"#16a34a",fontWeight:600,display:"flex",alignItems:"center",gap:4,
              background:"#f0fdf4",border:"1px solid #bbf7d0",borderRadius:99,padding:"3px 10px"}}>
              <i className="fa-solid fa-wand-magic-sparkles"/>From CV
            </span>
          )}
        </div>
        <p style={{color:"#64748b",fontSize:13,marginBottom:14}}>Saved locally · reused for all Quick Apply</p>
        <div style={{display:"flex",gap:8,marginBottom:8}}>
          <div style={{flex:1}}><label className="fl">First name *</label>
            <input type="text" value={p.first_name} onChange={e=>setP({...p,first_name:e.target.value})}/></div>
          <div style={{flex:1}}><label className="fl">Last name</label>
            <input type="text" value={p.last_name} onChange={e=>setP({...p,last_name:e.target.value})}/></div>
        </div>
        <div style={{display:"flex",gap:8,marginBottom:8}}>
          <div style={{flex:1}}><label className="fl">Email *</label>
            <input type="email" value={p.email} onChange={e=>setP({...p,email:e.target.value})}/></div>
          <div style={{flex:1}}><label className="fl">Phone *</label>
            <input type="tel" value={p.phone} onChange={e=>setP({...p,phone:e.target.value})}/></div>
        </div>
        <div style={{display:"flex",gap:8,marginBottom:14}}>
          <div style={{flex:1}}><label className="fl">Location</label>
            <input type="text" placeholder="City, State" value={p.location}
              onChange={e=>setP({...p,location:e.target.value})}/></div>
          <div style={{flex:1}}><label className="fl">Years exp.</label>
            <input type="number" min={0} value={p.years_experience}
              onChange={e=>setP({...p,years_experience:+e.target.value})}/></div>
        </div>
        <div style={{display:"flex",gap:8}}>
          <button className="btn btn-outline" style={{flex:1}} onClick={onCancel}>Cancel</button>
          <button className="btn btn-primary" style={{flex:2}} disabled={!ok}
            onClick={()=>{saveProfile(p);onSave(p);}}>Save & Apply</button>
        </div>
      </div>
    </div>
  );
}

// ── nav ───────────────────────────────────────────────────────────────────────
// ── Search loading screen ──────────────────────────────────────────────────────
const SEARCH_STAGES = [
  "Connecting to job boards",
  "Scanning Google Careers",
  "Querying Amazon & Apple",
  "Searching Microsoft & Meta",
  "Fetching OpenAI & Anthropic",
  "Scanning Greenhouse & Lever",
  "Reaching Remotive & RemoteOK",
  "Pulling Indeed & CareerBuilder",
  "Aggregating all 28 sources",
  "Germinating your job seeds",
  "Incubating your matches",
  "Coalescing job data",
  "Inferring best-fit roles",
  "Synthesising skill signals",
  "Distilling relevance scores",
  "Crystallising top results",
  "Calibrating career fit",
  "Orchestrating results",
  "Accomplishing the search",
  "Determining your best fits",
  "Creating your shortlist",
  "Blossoming opportunities",
  "Harvesting top matches",
  "Illuminating career paths",
  "Navigating the job market",
  "Weaving skill threads",
  "Polishing your profile match",
  "Finalising your shortlist",
];

// ── SVG Gears animation ───────────────────────────────────────────────────────
function Gears() {
  // Build a gear path: r=pitch radius, teeth count, tooth depth
  function gearPath(cx:number,cy:number,r:number,teeth:number,toothH:number):string {
    const pts:string[]=[];
    for(let i=0;i<teeth;i++){
      const a0=(i/teeth)*Math.PI*2;
      const a1=((i+0.35)/teeth)*Math.PI*2;
      const a2=((i+0.65)/teeth)*Math.PI*2;
      const a3=((i+1)/teeth)*Math.PI*2;
      const ro=r+toothH, ri=r-toothH*0.25;
      pts.push(
        `${cx+ri*Math.cos(a0)} ${cy+ri*Math.sin(a0)}`,
        `${cx+ro*Math.cos(a1)} ${cy+ro*Math.sin(a1)}`,
        `${cx+ro*Math.cos(a2)} ${cy+ro*Math.sin(a2)}`,
        `${cx+ri*Math.cos(a3)} ${cy+ri*Math.sin(a3)}`,
      );
    }
    return "M "+pts.join(" L ")+" Z";
  }

  // Gear specs: [cx, cy, r, teeth, toothH, color, spinDuration, direction]
  const gears:[number,number,number,number,number,string,number,string][] = [
    [90,  90,  44, 14, 9,  "#6366f1", 7,  "spin"],          // large – slow CW
    [178, 68,  30, 10, 7,  "#818cf8", 4.8,"spin-rev"],       // medium – CCW
    [210, 135, 20, 7,  5,  "#a78bfa", 3.2,"spin"],           // small – CW
    [58,  155, 26, 9,  6,  "#c4b5fd", 4.2,"spin-rev"],       // medium-small – CCW
  ];

  return (
    <svg width={260} height={210} viewBox="0 0 260 210" style={{overflow:"visible"}}>
      <defs>
        {gears.map(([,,r,,,color,dur,dir],i)=>(
          <radialGradient key={i} id={`gc${i}`} cx="40%" cy="35%">
            <stop offset="0%" stopColor={color} stopOpacity=".9"/>
            <stop offset="100%" stopColor={color} stopOpacity=".5"/>
          </radialGradient>
        ))}
      </defs>
      {gears.map(([cx,cy,r,teeth,th,color,dur,dir],i)=>(
        <g key={i} style={{transformOrigin:`${cx}px ${cy}px`,animation:`${dir} ${dur}s linear infinite`}}>
          <path d={gearPath(cx,cy,r,teeth,th)} fill={`url(#gc${i})`}
            stroke={color} strokeWidth="1.5" strokeLinejoin="round"/>
          <circle cx={cx} cy={cy} r={r*0.38} fill="#fff" opacity=".9"/>
          <circle cx={cx} cy={cy} r={r*0.14} fill={color}/>
        </g>
      ))}
    </svg>
  );
}

const QUOTES = [
  // Career & Job Search
  {text:"The secret of getting ahead is getting started.",author:"Mark Twain"},
  {text:"Every job offer begins with a single application.",author:"CareerCopilot AI"},
  {text:"Your career is the sum of every brave decision you make.",author:"CareerCopilot AI"},
  {text:"The right opportunity is out there — we're finding it right now.",author:"CareerCopilot AI"},
  {text:"Success is where preparation and opportunity meet.",author:"Bobby Unser"},
  {text:"Opportunities don't happen. You create them.",author:"Chris Grosser"},
  {text:"The only way to do great work is to love what you do.",author:"Steve Jobs"},
  {text:"Your next chapter starts with one courageous application.",author:"CareerCopilot AI"},
  {text:"Don't wait for the perfect moment; take the moment and make it perfect.",author:"Zoey Sayward"},
  {text:"The best time to plant a tree was 20 years ago. The second best time is now.",author:"Chinese Proverb"},
  // Perseverance
  {text:"It always seems impossible until it's done.",author:"Nelson Mandela"},
  {text:"Believe you can and you're halfway there.",author:"Theodore Roosevelt"},
  {text:"The expert in anything was once a beginner.",author:"Helen Hayes"},
  {text:"Fall seven times, stand up eight.",author:"Japanese Proverb"},
  {text:"Persistence guarantees that results are inevitable.",author:"Paramahansa Yogananda"},
  {text:"Keep going. Everything you need will come to you at the perfect time.",author:"Unknown"},
  {text:"The road to success is dotted with many tempting parking spaces.",author:"Will Rogers"},
  {text:"Don't watch the clock; do what it does. Keep going.",author:"Sam Levenson"},
  {text:"Energy and persistence conquer all things.",author:"Benjamin Franklin"},
  {text:"You are never too old to set another goal or to dream a new dream.",author:"C.S. Lewis"},
  // Success & Achievement
  {text:"Success usually comes to those who are too busy to be looking for it.",author:"Henry David Thoreau"},
  {text:"I find that the harder I work, the more luck I seem to have.",author:"Thomas Jefferson"},
  {text:"The future belongs to those who believe in the beauty of their dreams.",author:"Eleanor Roosevelt"},
  {text:"A year from now you may wish you had started today.",author:"Karen Lamb"},
  {text:"Success is not the key to happiness. Happiness is the key to success.",author:"Albert Schweitzer"},
  {text:"Don't be afraid to give up the good to go for the great.",author:"John D. Rockefeller"},
  {text:"There are no shortcuts to any place worth going.",author:"Beverly Sills"},
  {text:"I never dreamed about success. I worked for it.",author:"Estée Lauder"},
  {text:"The difference between ordinary and extraordinary is that little extra.",author:"Jimmy Johnson"},
  {text:"Start where you are. Use what you have. Do what you can.",author:"Arthur Ashe"},
  // Growth & Learning
  {text:"Live as if you were to die tomorrow. Learn as if you were to live forever.",author:"Mahatma Gandhi"},
  {text:"An investment in knowledge pays the best interest.",author:"Benjamin Franklin"},
  {text:"Education is the passport to the future.",author:"Malcolm X"},
  {text:"The more that you read, the more things you will know.",author:"Dr. Seuss"},
  {text:"Develop a passion for learning. If you do, you will never cease to grow.",author:"Anthony J. D'Angelo"},
  {text:"Change is the end result of all true learning.",author:"Leo Buscaglia"},
  {text:"The capacity to learn is a gift; the ability to learn is a skill.",author:"Brian Herbert"},
  {text:"Anyone who stops learning is old, whether at twenty or eighty.",author:"Henry Ford"},
  {text:"Curiosity is the engine of achievement.",author:"Ken Robinson"},
  {text:"Growth is never by mere chance; it is the result of forces working together.",author:"James Cash Penney"},
  // Leadership & Impact
  {text:"The greatest leader is not necessarily the one who does the greatest things.",author:"Ronald Reagan"},
  {text:"Before you are a leader, success is all about growing yourself.",author:"Jack Welch"},
  {text:"A leader is one who knows the way, goes the way, and shows the way.",author:"John C. Maxwell"},
  {text:"Management is doing things right; leadership is doing the right things.",author:"Peter Drucker"},
  {text:"The function of leadership is to produce more leaders, not more followers.",author:"Ralph Nader"},
  {text:"To handle yourself, use your head; to handle others, use your heart.",author:"Eleanor Roosevelt"},
  {text:"Innovation distinguishes between a leader and a follower.",author:"Steve Jobs"},
  {text:"Good leaders must first become good servants.",author:"Robert K. Greenleaf"},
  {text:"Be the change that you wish to see in the world.",author:"Mahatma Gandhi"},
  {text:"You don't build a business, you build people, then people build the business.",author:"Zig Ziglar"},
  // Dreams & Goals
  {text:"All our dreams can come true, if we have the courage to pursue them.",author:"Walt Disney"},
  {text:"The biggest adventure you can take is to live the life of your dreams.",author:"Oprah Winfrey"},
  {text:"Dream big and dare to fail.",author:"Norman Vaughan"},
  {text:"Go confidently in the direction of your dreams.",author:"Henry David Thoreau"},
  {text:"Don't limit your challenges; challenge your limits.",author:"Jerry Dunn"},
  {text:"You have to dream before your dreams can come true.",author:"A.P.J. Abdul Kalam"},
  {text:"Set your goals high, and don't stop till you get there.",author:"Bo Jackson"},
  {text:"The secret of achievement is to hold a picture of a successful outcome.",author:"Henry David Thoreau"},
  {text:"Goals are dreams with deadlines.",author:"Diana Scharf"},
  {text:"Aim for the moon. If you miss, you may hit a star.",author:"W. Clement Stone"},
  // Mindset & Attitude
  {text:"Whether you think you can, or you think you can't — you're right.",author:"Henry Ford"},
  {text:"Your attitude, not your aptitude, will determine your altitude.",author:"Zig Ziglar"},
  {text:"The only limit to our realization of tomorrow is our doubts of today.",author:"Franklin D. Roosevelt"},
  {text:"Act as if what you do makes a difference. It does.",author:"William James"},
  {text:"Positive thinking will let you do everything better than negative thinking.",author:"Zig Ziglar"},
  {text:"We are what we repeatedly do. Excellence, then, is not an act but a habit.",author:"Aristotle"},
  {text:"Mindset is everything. Feed it well.",author:"CareerCopilot AI"},
  {text:"You miss 100% of the shots you don't take.",author:"Wayne Gretzky"},
  {text:"In the middle of every difficulty lies opportunity.",author:"Albert Einstein"},
  {text:"Life is 10% what happens to you and 90% how you react to it.",author:"Charles R. Swindoll"},
  // Courage & Risk
  {text:"Only those who dare to fail greatly can ever achieve greatly.",author:"Robert F. Kennedy"},
  {text:"Security is mostly a superstition. Life is either a daring adventure or nothing.",author:"Helen Keller"},
  {text:"Do one thing every day that scares you.",author:"Eleanor Roosevelt"},
  {text:"Fortune favors the bold.",author:"Virgil"},
  {text:"It takes courage to grow up and become who you really are.",author:"E.E. Cummings"},
  {text:"You gain strength, courage, and confidence by every experience in which you really stop to look fear in the face.",author:"Eleanor Roosevelt"},
  {text:"Everything you've ever wanted is on the other side of fear.",author:"George Addair"},
  {text:"The greatest risk is not taking any risk.",author:"Mark Zuckerberg"},
  {text:"Take risks: if you win, you will be happy; if you lose, you will be wise.",author:"Unknown"},
  {text:"Twenty years from now you will be more disappointed by the things you didn't do.",author:"Mark Twain"},
  // Time & Productivity
  {text:"Lost time is never found again.",author:"Benjamin Franklin"},
  {text:"The key is not to prioritize what's on your schedule, but to schedule your priorities.",author:"Stephen Covey"},
  {text:"Time is the most valuable thing a man can spend.",author:"Theophrastus"},
  {text:"Either you run the day, or the day runs you.",author:"Jim Rohn"},
  {text:"If you want something done, ask a busy person.",author:"Lucille Ball"},
  {text:"Productivity is never an accident. It is always the result of commitment to excellence.",author:"Paul J. Meyer"},
  {text:"Focus on being productive instead of busy.",author:"Tim Ferriss"},
  {text:"You don't need more time. You need more focus.",author:"CareerCopilot AI"},
  {text:"Plan your work for today and every day, then work your plan.",author:"Margaret Thatcher"},
  {text:"The way to get started is to quit talking and begin doing.",author:"Walt Disney"},
  // Tech & Innovation
  {text:"The best way to predict the future is to create it.",author:"Peter Drucker"},
  {text:"Technology is best when it brings people together.",author:"Matt Mullenweg"},
  {text:"The advance of technology is based on making it fit in so that you don't really even notice it.",author:"Bill Gates"},
  {text:"Move fast and build things.",author:"CareerCopilot AI"},
  {text:"Any sufficiently advanced technology is indistinguishable from magic.",author:"Arthur C. Clarke"},
  {text:"Software is eating the world — be the chef.",author:"CareerCopilot AI"},
  {text:"The internet is becoming the town square for the global village.",author:"Bill Gates"},
  {text:"AI won't replace you; a person using AI will.",author:"CareerCopilot AI"},
  {text:"Data is the new oil. Refined minds are the new refineries.",author:"CareerCopilot AI"},
  {text:"Every great developer you know got there by solving problems they were unqualified to solve.",author:"Patrick McKenzie"},
  // Inspiration & Life
  {text:"In three words I can sum up everything I've learned about life: it goes on.",author:"Robert Frost"},
  {text:"The purpose of our lives is to be happy.",author:"Dalai Lama"},
  {text:"You only live once, but if you do it right, once is enough.",author:"Mae West"},
  {text:"Life is what happens when you're busy making other plans.",author:"John Lennon"},
  {text:"Spread love everywhere you go. Let no one ever come to you without leaving happier.",author:"Mother Teresa"},
  {text:"When you reach the end of your rope, tie a knot in it and hang on.",author:"Franklin D. Roosevelt"},
  {text:"Always remember that you are absolutely unique. Just like everyone else.",author:"Margaret Mead"},
  {text:"Do not go where the path may lead, go instead where there is no path and leave a trail.",author:"Ralph Waldo Emerson"},
  {text:"Not all those who wander are lost.",author:"J.R.R. Tolkien"},
  {text:"You are braver than you believe, stronger than you seem, and smarter than you think.",author:"A.A. Milne"},
];

function SearchLoadingScreen({jobCount, query}: {jobCount:number; query:string}) {
  const [stageIdx,setStageIdx] = useState(0);
  const [dots,setDots]         = useState(".");
  const [quoteIdx,setQuoteIdx] = useState(()=>Math.floor(Math.random()*QUOTES.length));
  const [quoteFade,setQuoteFade] = useState(true);
  const quote = QUOTES[quoteIdx];

  useEffect(()=>{
    const t = setInterval(()=>setStageIdx(i=>(i+1)%SEARCH_STAGES.length), 2200);
    return ()=>clearInterval(t);
  },[]);

  useEffect(()=>{
    const t = setInterval(()=>setDots(d=>d.length>=3?".":"d"+"."), 500);
    return ()=>clearInterval(t);
  },[]);

  // Cycle quotes every 5 seconds with fade
  useEffect(()=>{
    const t = setInterval(()=>{
      setQuoteFade(false);
      setTimeout(()=>{ setQuoteIdx(i=>(i+1)%QUOTES.length); setQuoteFade(true); }, 400);
    }, 10000);
    return ()=>clearInterval(t);
  },[]);

  const stage = SEARCH_STAGES[stageIdx];
  const progress = Math.min(96, Math.round((stageIdx/SEARCH_STAGES.length)*100));

  return (
    <div style={{
      minHeight:380, display:"flex", flexDirection:"column", alignItems:"center",
      justifyContent:"center", padding:"32px 20px", textAlign:"center",
      background:"linear-gradient(135deg,#f0f4ff 0%,#faf5ff 50%,#f0fdf4 100%)",
      borderRadius:20, border:"1px solid #e2e8f0",
      boxShadow:"0 8px 32px rgba(99,102,241,.08)",
      animation:"fadeIn .4s ease",
    }}>
      {/* Animated icon ring */}
      <div style={{position:"relative",marginBottom:24}}>
        <div style={{
          width:88,height:88,borderRadius:"50%",
          background:"linear-gradient(135deg,#6366f1,#818cf8)",
          display:"flex",alignItems:"center",justifyContent:"center",
          boxShadow:"0 0 0 8px rgba(99,102,241,.12), 0 0 0 16px rgba(99,102,241,.06)",
          animation:"glow 2s ease-in-out infinite",
        }}>
          <i className="fa-solid fa-magnifying-glass" style={{fontSize:32,color:"#fff"}}/>
        </div>
        {/* Orbiting dot */}
        <div style={{
          position:"absolute",top:-4,right:-4,
          width:20,height:20,borderRadius:"50%",
          background:"#f59e0b",
          boxShadow:"0 2px 8px rgba(245,158,11,.5)",
          display:"flex",alignItems:"center",justifyContent:"center",fontSize:10,color:"#fff",fontWeight:800,
          animation:"spin 3s linear infinite",
        }}>★</div>
      </div>

      {/* Live status */}
      <div style={{fontWeight:700,fontSize:16,color:"#0f172a",marginBottom:6,minHeight:24,transition:"all .3s"}}>
        {stage}
      </div>

      {/* Jobs found so far */}
      {jobCount>0&&(
        <div style={{
          display:"inline-flex",alignItems:"center",gap:8,
          background:"linear-gradient(135deg,#6366f1,#818cf8)",
          color:"#fff",borderRadius:99,padding:"6px 18px",
          fontWeight:700,fontSize:14,marginBottom:12,
          boxShadow:"0 4px 12px rgba(99,102,241,.3)",
        }}>
          <i className="fa-solid fa-bolt"/>
          {jobCount} job{jobCount!==1?"s":""} found so far — streaming more…
        </div>
      )}

      {/* Progress bar */}
      <div style={{width:"100%",maxWidth:360,marginBottom:16}}>
        <div style={{display:"flex",justifyContent:"space-between",fontSize:11,color:"#94a3b8",marginBottom:4}}>
          <span>Searching {query.split(",").slice(0,2).map(q=>q.trim()).join(", ")}</span>
          <span>{progress}%</span>
        </div>
        <div style={{height:6,background:"#e2e8f0",borderRadius:99,overflow:"hidden"}}>
          <div style={{
            height:"100%",borderRadius:99,
            background:"linear-gradient(90deg,#6366f1,#818cf8,#a78bfa)",
            width:`${progress}%`,
            transition:"width .5s ease",
          }}/>
        </div>
        <div style={{fontSize:11,color:"#94a3b8",marginTop:4,textAlign:"right"}}>
          {SEARCH_STAGES.length - stageIdx - 1} step{SEARCH_STAGES.length-stageIdx-1!==1?"s":""} remaining
        </div>
      </div>

      {/* Motivating quote — cycles every 5 s */}
      <div style={{
        maxWidth:400,padding:"14px 18px",
        background:"rgba(255,255,255,.8)",backdropFilter:"blur(8px)",
        borderRadius:12,border:"1px solid #e2e8f0",
        boxShadow:"0 2px 8px rgba(0,0,0,.04)",
        transition:"opacity .4s ease",opacity:quoteFade?1:0,
      }}>
        <i className="fa-solid fa-quote-left" style={{color:"#c7d2fe",fontSize:18,marginBottom:6,display:"block"}}/>
        <p className="rainbow-text" style={{fontSize:13,fontWeight:800,fontStyle:"italic",lineHeight:1.6,margin:"0 0 6px"}}>
          "{quote.text}"
        </p>
        <p style={{fontSize:11,color:"#94a3b8",fontWeight:600,margin:0}}>— {quote.author}</p>
      </div>

      {/* Pulsing dots */}
      <div style={{marginTop:16,display:"flex",gap:6}}>
        {[0,1,2].map(i=>(
          <div key={i} style={{
            width:8,height:8,borderRadius:"50%",
            background:"#6366f1",opacity:.3,
            animation:`pulse 1.2s ease-in-out ${i*0.2}s infinite`,
          }}/>
        ))}
      </div>
    </div>
  );
}

// ── Slim live strip shown while jobs are streaming in ────────────────────────
function LiveSearchStrip({jobCount}:{jobCount:number}) {
  const [stageIdx,setStageIdx]=useState(0);
  useEffect(()=>{
    const t=setInterval(()=>setStageIdx(i=>(i+1)%SEARCH_STAGES.length),2200);
    return()=>clearInterval(t);
  },[]);
  return (
    <div style={{
      display:"flex",alignItems:"center",gap:10,flexWrap:"wrap",
      marginBottom:10,padding:"8px 14px",
      background:"linear-gradient(135deg,#eef2ff,#f5f3ff)",
      border:"1px solid #c7d2fe",borderRadius:12,
      boxShadow:"0 2px 8px rgba(99,102,241,.08)",
    }}>
      {/* Spinning mini gear */}
      <svg width={22} height={22} viewBox="0 0 22 22" style={{flexShrink:0,animation:"spin 3s linear infinite"}}>
        <path d="M11 3.5a1 1 0 0 1 1 1v.8a5.5 5.5 0 0 1 1.9.8l.6-.6a1 1 0 0 1 1.4 1.4l-.6.6c.4.6.7 1.2.8 1.9h.8a1 1 0 0 1 0 2h-.8a5.5 5.5 0 0 1-.8 1.9l.6.6a1 1 0 0 1-1.4 1.4l-.6-.6a5.5 5.5 0 0 1-1.9.8v.8a1 1 0 0 1-2 0v-.8a5.5 5.5 0 0 1-1.9-.8l-.6.6a1 1 0 0 1-1.4-1.4l.6-.6A5.5 5.5 0 0 1 5.3 12h-.8a1 1 0 0 1 0-2h.8a5.5 5.5 0 0 1 .8-1.9l-.6-.6a1 1 0 0 1 1.4-1.4l.6.6A5.5 5.5 0 0 1 9.5 5.3v-.8a1 1 0 0 1 1-1h.5zm0 4a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z"
          fill="#6366f1"/>
      </svg>
      <span style={{fontWeight:800,fontSize:14,flex:1,
        overflow:"hidden",textOverflow:"ellipsis",whiteSpace:"nowrap",
        background:"linear-gradient(135deg,#4f46e5,#7c3aed)",
        WebkitBackgroundClip:"text",WebkitTextFillColor:"transparent",backgroundClip:"text"}}>
        {SEARCH_STAGES[stageIdx]}…
      </span>
      <span style={{
        display:"inline-flex",alignItems:"center",gap:5,
        background:"linear-gradient(135deg,#6366f1,#818cf8)",
        color:"#fff",borderRadius:99,padding:"3px 12px",
        fontWeight:800,fontSize:12,flexShrink:0,
        boxShadow:"0 2px 8px rgba(99,102,241,.3)",
      }}>
        <i className="fa-solid fa-bolt" style={{fontSize:10}}/>
        {jobCount} found
      </span>
    </div>
  );
}

// ── Full loading experience — gears + stage word + bold quote ────────────────
function SearchLoadingBanner({jobCount, query}: {jobCount:number; query:string}) {
  const [stageIdx,setStageIdx]   = useState(0);
  const [quoteIdx,setQuoteIdx]   = useState(()=>Math.floor(Math.random()*QUOTES.length));
  const [quoteFade,setQuoteFade] = useState(true);
  const [stageFade,setStageFade] = useState(true);
  const quote = QUOTES[quoteIdx];
  const stage = SEARCH_STAGES[stageIdx];
  const progress = Math.min(96, Math.round((stageIdx/SEARCH_STAGES.length)*100));

  useEffect(()=>{
    const t=setInterval(()=>{
      setStageFade(false);
      setTimeout(()=>{ setStageIdx(i=>(i+1)%SEARCH_STAGES.length); setStageFade(true); }, 350);
    }, 2200);
    return()=>clearInterval(t);
  },[]);

  useEffect(()=>{
    const t=setInterval(()=>{
      setQuoteFade(false);
      setTimeout(()=>{ setQuoteIdx(i=>(i+1)%QUOTES.length); setQuoteFade(true); }, 400);
    }, 10000);
    return()=>clearInterval(t);
  },[]);

  return (
    <div style={{
      display:"flex",flexDirection:"column",alignItems:"center",justifyContent:"center",
      textAlign:"center",padding:"28px 20px 20px",marginBottom:14,
      background:"linear-gradient(135deg,#f0f4ff 0%,#faf5ff 50%,#f0fdf4 100%)",
      borderRadius:20,border:"1px solid #e2e8f0",
      boxShadow:"0 8px 32px rgba(99,102,241,.07)",
      animation:"fadeIn .4s ease",
    }}>
      {/* Gears */}
      <Gears/>

      {/* Stage word — incubating / coalescing / inferring… */}
      <div style={{
        marginTop:4,marginBottom:6,
        fontSize:22,fontWeight:900,letterSpacing:"-0.02em",
        background:"linear-gradient(135deg,#4f46e5,#7c3aed)",
        WebkitBackgroundClip:"text",WebkitTextFillColor:"transparent",backgroundClip:"text",
        transition:"opacity .35s ease",opacity:stageFade?1:0,minHeight:30,
      }}>
        {stage}…
      </div>

      {/* Live counter badge */}
      <div style={{
        display:"inline-flex",alignItems:"center",gap:7,marginBottom:14,
        background: jobCount>0 ? "linear-gradient(135deg,#6366f1,#818cf8)" : "rgba(99,102,241,.12)",
        color: jobCount>0 ? "#fff" : "#6366f1",
        borderRadius:99,padding:"6px 18px",fontWeight:800,fontSize:14,
        boxShadow: jobCount>0 ? "0 4px 14px rgba(99,102,241,.35)" : "none",
        transition:"all .4s ease",
      }}>
        <i className="fa-solid fa-bolt"/>
        {jobCount===0 ? "Reaching all 28 sources…" : `${jobCount} job${jobCount!==1?"s":""} found so far`}
      </div>

      {/* Progress bar */}
      <div style={{width:"100%",maxWidth:380,marginBottom:18}}>
        <div style={{height:6,background:"#ddd6fe",borderRadius:99,overflow:"hidden"}}>
          <div style={{
            height:"100%",borderRadius:99,
            background:"linear-gradient(90deg,#6366f1,#818cf8,#a78bfa)",
            width:`${progress}%`,transition:"width .6s ease",
          }}/>
        </div>
        <div style={{display:"flex",justifyContent:"space-between",fontSize:10,color:"#94a3b8",marginTop:3}}>
          <span>28 sources · real-time stream</span>
          <span>{progress}%</span>
        </div>
      </div>

      {/* Bold cycling quote */}
      <div style={{
        maxWidth:480,padding:"14px 20px",
        background:"rgba(255,255,255,.85)",backdropFilter:"blur(8px)",
        borderRadius:14,border:"1px solid #e2e8f0",
        boxShadow:"0 2px 12px rgba(0,0,0,.05)",
        transition:"opacity .4s ease",opacity:quoteFade?1:0,
      }}>
        <i className="fa-solid fa-quote-left" style={{color:"#c7d2fe",fontSize:16,marginBottom:6,display:"block"}}/>
        <p className="rainbow-text" style={{fontSize:15,fontWeight:800,lineHeight:1.55,margin:"0 0 8px",fontStyle:"italic"}}>
          "{quote.text}"
        </p>
        <p style={{fontSize:12,color:"#6366f1",fontWeight:700,margin:0,letterSpacing:".03em"}}>
          — {quote.author}
        </p>
      </div>
    </div>
  );
}

const STEP_ICONS: Record<Step,string> = {
  upload:"fa-upload", results:"fa-list", optimize:"fa-wand-magic-sparkles",
  apply:"fa-paper-plane", applications:"fa-briefcase",
};

function Nav({step,onBack,onHome,appCount}:{step:Step;onBack():void;onHome():void;appCount:number}) {
  const idx=STEP_ORDER.indexOf(step);
  return (
    <div style={{display:"flex",alignItems:"center",justifyContent:"space-between",marginBottom:12,
      background:"rgba(255,255,255,.7)",backdropFilter:"blur(8px)",border:"1px solid #f1f5f9",
      borderRadius:10,padding:"8px 14px"}}>
      <div style={{display:"flex",alignItems:"center",gap:4,fontSize:13,flexWrap:"wrap"}}>
        {STEP_ORDER.slice(0,4).map((s,i)=>{
          const isActive=s===step;
          const isPast=STEP_ORDER.indexOf(s)<idx;
          return (
            <span key={s} style={{display:"flex",alignItems:"center",gap:4}}>
              {i>0&&<i className="fa-solid fa-chevron-right" style={{fontSize:9,color:"#cbd5e1"}}/>}
              <span style={{display:"flex",alignItems:"center",gap:5,padding:"3px 8px",borderRadius:6,
                background:isActive?"#eef2ff":"transparent",
                color:isActive?"#4f46e5":isPast?"#16a34a":"#94a3b8",fontWeight:isActive?700:400}}>
                <i className={`fa-solid ${STEP_ICONS[s]}`} style={{fontSize:11}}/>
                <span style={{fontSize:12}}>{STEP_LABELS[s]}</span>
                {isPast&&<i className="fa-solid fa-check" style={{fontSize:9,color:"#16a34a"}}/>}
              </span>
            </span>
          );
        })}
      </div>
      <div style={{display:"flex",gap:6}}>
        {step!=="upload"&&step!=="applications"&&(
          <button onClick={onBack} tabIndex={0} title="Esc"
            style={{padding:"5px 11px",border:"1.5px solid #e2e8f0",
            borderRadius:7,background:"#fff",cursor:"pointer",fontSize:12,color:"#475569",
            display:"flex",alignItems:"center",gap:5}}>
            <i className="fa-solid fa-arrow-left"/>Back</button>
        )}
        <button onClick={onHome} tabIndex={0} title="Alt+H"
          style={{padding:"5px 11px",border:"1.5px solid #6366f1",
          borderRadius:7,background:"#fff",cursor:"pointer",fontSize:12,color:"#6366f1",fontWeight:600,
          display:"flex",alignItems:"center",gap:5}}>
          <i className="fa-solid fa-house"/>Home</button>
      </div>
    </div>
  );
}

// ── main ──────────────────────────────────────────────────────────────────────

export default function App() {
  const [step,setStep]   = useState<Step>(()=>{
    const s=loadCVSession();
    // Only restore non-upload step if we actually have a resumeId
    return (s.resumeId&&s.step!=="upload")?s.step:"upload";
  });
  const [error,setError] = useState<string|null>(null);

  // upload — restored from localStorage on refresh
  const fileRef=useRef<HTMLInputElement>(null);
  const [fileName,setFileName]   = useState(()=>loadCVSession().fileName);
  const [resumeId,setResumeId]   = useState(()=>loadCVSession().resumeId);
  const [query,setQuery]         = useState(()=>loadCVSession().resumeId ? loadPrefs().query : "");
  const [country,setCountry]     = useState(()=>loadPrefs().country);
  const [wRemote,setWRemote]     = useState(()=>loadPrefs().wRemote);
  const [wOnsite,setWOnsite]     = useState(()=>loadPrefs().wOnsite);
  const [wHybrid,setWHybrid]     = useState(()=>loadPrefs().wHybrid);
  const [extracting,setExtracting] = useState(false);

  // results
  const [jobs,setJobs]             = useState<JobItem[]>([]);
  const [streamDone,setStreamDone] = useState(false);
  const esRef = useRef<EventSource|null>(null);

  // analysis / filter state (all client-side)
  const [fCountry,setFCountry]   = useState("All");
  const [fState,setFState]       = useState("All");
  const [fCity,setFCity]         = useState("");
  const [fTypes,setFTypes]       = useState<string[]>([]);
  const [fModes,setFModes]       = useState<string[]>([]);
  const [fSkills,setFSkills]     = useState<string[]>([]);
  const [fSources,setFSources]       = useState<string[]>([]);
  const [fCompanies,setFCompanies]   = useState<string[]>([]);
  const [excludeCompanies,setExcludeCompanies] = useState(false);
  const [sortKey,setSortKey]     = useState<SortKey>("relevance");
  const [hideApplied,setHideApplied] = useState(()=>loadPrefs().hideApplied);
  const [minRelevance,setMinRelevance] = useState(0);

  // bulk select for auto-apply
  const [checkedIds,setCheckedIds]   = useState<Set<string>>(new Set());
  const [bulkApplying,setBulkApplying] = useState(false);
  const [bulkProgress,setBulkProgress] = useState<{current:number;total:number}>({current:0,total:0});
  const bulkStopRef = useRef(false); // set to true to abort in-flight parallel apply

  // per-job apply status
  const [applyStatus,setApplyStatus] = useState<Record<string,ApplyStatus>>({});
  const [applyMsg,setApplyMsg]       = useState<Record<string,string>>({});
  const [profileModalJob,setProfileModalJob] = useState<JobItem|null>(null);

  // optimize + full apply
  const [selectedJob,setSelectedJob]       = useState<JobItem|null>(null);
  const [scoringJobId,setScoringJobId]     = useState<string|null>(null);
  const [optimizeResult,setOptimizeResult] = useState<OptimizeResult|null>(null);
  const [profile,setProfile]               = useState<Profile>(loadProfile());
  const [applying,setApplying]             = useState(false);
  const [applyResult,setApplyResult]       = useState<ApplyResult|null>(null);

  // ── pre-optimisation cache ─────────────────────────────────────────────────
  const preOptCache       = useRef<Map<string,OptimizeResult>>(new Map());
  const preOptInProgress  = useRef<Set<string>>(new Set());
  const [preOptReady,setPreOptReady] = useState<Set<string>>(new Set());
  const fillPreOptRef     = useRef<()=>void>(()=>{});
  const prevEmailRef      = useRef<string>("");
  // Semaphore: max 2 concurrent LLM/optimize calls to avoid exhausting GPU VRAM
  const llmSlots          = useRef<number>(0);
  const LLM_MAX           = 2;

  useEffect(()=>{
    if(!applyResult?.success) return;
    const t = setTimeout(()=>{
      if(selectedJob) setJobs(prev=>prev.filter(j=>j.id!==selectedJob.id));
      setStep("results");
      setApplyResult(null);
    },3000);
    return ()=>clearTimeout(t);
  },[applyResult,selectedJob]);

  // applications tab
  const [applications,setApplications] = useState<ApplicationRecord[]>(()=>loadApplications(loadProfile().email||undefined));
  const [viewedIds,setViewedIds]       = useState<Set<string>>(()=>loadViewedIds());
  const [appFilter,setAppFilter]       = useState("All");
  const [detailApp,setDetailApp]       = useState<ApplicationRecord|null>(null);
  const [appSearch,setAppSearch]       = useState("");

  // ── Sync localStorage applications to backend on first load ─────────────
  useEffect(()=>{
    if(applications.length>0){
      fetch(`${API}/applications/sync`,{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({applications,user_email:profile.email}),
      }).catch(()=>{});
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[]);  // only on mount

  // ── Persist CV session (resumeId, fileName, step) ────────────────────────
  // Never persist optimize/apply steps — they depend on in-session state that
  // isn't stored; on refresh we fall back to "results" so the list is visible.
  useEffect(()=>{
    const safeStep: Step = (step==="optimize"||step==="apply") ? "results" : step;
    saveCVSession({resumeId,fileName,step:safeStep});
  },[resumeId,fileName,step]);

  // ── Persist search prefs whenever they change ─────────────────────────────
  useEffect(()=>{ savePrefs({query,country,wRemote,wOnsite,wHybrid,hideApplied}); },[query,country,wRemote,wOnsite,wHybrid,hideApplied]);

  // ── Auto-save profile whenever it changes ─────────────────────────────────
  useEffect(()=>{ saveProfile(profile); },[profile]);

  // ── Reload application list when CV email is identified/changes ───────────
  useEffect(()=>{
    const e = profile.email?.trim().toLowerCase() || "";
    if(e && e !== prevEmailRef.current){
      prevEmailRef.current = e;
      setApplications(loadApplications(e));
    }
  },[profile.email]);

  // ── Keyboard shortcuts ────────────────────────────────────────────────────
  useEffect(()=>{
    const handler=(e:KeyboardEvent)=>{
      const tag=(e.target as HTMLElement).tagName;
      const isTyping=tag==="INPUT"||tag==="TEXTAREA"||tag==="SELECT";
      // Escape: close modal or go back
      if(e.key==="Escape"){
        if(profileModalJob){setProfileModalJob(null);return;}
        if(step!=="upload"&&step!=="applications"){goBack();}
        return;
      }
      if(isTyping) return; // don't fire shortcuts when typing
      // Alt+H → Home
      if(e.altKey&&e.key.toLowerCase()==="h"){e.preventDefault();resetAll();return;}
      // Alt+A → Applications
      if(e.altKey&&e.key.toLowerCase()==="a"){e.preventDefault();setStep("applications");return;}
      // Alt+U → Upload (home)
      if(e.altKey&&e.key.toLowerCase()==="u"){e.preventDefault();resetAll();return;}
    };
    document.addEventListener("keydown",handler);
    return()=>document.removeEventListener("keydown",handler);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[profileModalJob,step]);

  // ── derived: country/state/type/mode/skill counts from raw jobs ───────────
  const countryCounts = useMemo(()=>{
    const m:Record<string,number>={};
    jobs.forEach(j=>{const c=extractCountry(j.location);if(c)m[c]=(m[c]||0)+1;});
    return Object.entries(m).sort((a,b)=>b[1]-a[1]);
  },[jobs]);

  const stateCounts = useMemo(()=>{
    const src = fCountry==="All"?jobs:jobs.filter(j=>extractCountry(j.location)===fCountry||isWorldwideRemote(j.location));
    const m:Record<string,number>={};
    src.forEach(j=>{const s=extractState(j.location);if(s)m[s]=(m[s]||0)+1;});
    return Object.entries(m).sort((a,b)=>b[1]-a[1]);
  },[jobs,fCountry]);

  const typeCounts = useMemo(()=>{
    const m:Record<string,number>={};
    jobs.forEach(j=>{const t=normalizeJobType(j.employment_type);if(t)m[t]=(m[t]||0)+1;});
    return Object.entries(m).sort((a,b)=>b[1]-a[1]);
  },[jobs]);

  const modeCounts = useMemo(()=>({
    Remote: jobs.filter(j=>j.remote||isWorldwideRemote(j.location)).length,
    "On-site": jobs.filter(j=>!j.remote&&!isWorldwideRemote(j.location)).length,
    Hybrid: jobs.filter(j=>j.description_snippet.toLowerCase().includes("hybrid")).length,
  }),[jobs]);

  const sourceCounts = useMemo(()=>{
    const m:Record<string,number>={};
    jobs.forEach(j=>{if(j.source)m[j.source]=(m[j.source]||0)+1;});
    return Object.entries(m).sort((a,b)=>b[1]-a[1]);
  },[jobs]);

  const companyCounts = useMemo(()=>{
    const m:Record<string,number>={};
    jobs.forEach(j=>{if(j.company?.trim())m[j.company.trim()]=(m[j.company.trim()]||0)+1;});
    return Object.entries(m).sort((a,b)=>b[1]-a[1]).slice(0,60); // top 60
  },[jobs]);

  const skillCounts = useMemo(()=>{
    const m:Record<string,number>={};
    jobs.forEach(j=>j.tags.forEach(t=>{if(t.trim())m[t.trim()]=(m[t.trim()]||0)+1;}));
    return Object.entries(m).sort((a,b)=>b[1]-a[1]);
  },[jobs]);

  // applied job IDs (don't show in results once applied)
  const appliedIds = useMemo(()=>new Set(applications.map(a=>a.jobId)),[applications]);

  // ── visible jobs: apply all client filters ────────────────────────────────
  const visibleJobs = useMemo(()=>{
    let list = [...jobs];

    // Hide applied jobs when checkbox on
    if(hideApplied) list=list.filter(j=>!appliedIds.has(j.id));

    // Minimum relevance filter
    if(minRelevance > 0) list=list.filter(j=>(j.relevance??0)>=minRelevance);

    // Country filter
    if(fCountry!=="All"){
      if(fCountry==="Remote"){
        // Only truly worldwide remote — not "Remote, USA" etc.
        list=list.filter(j=>isWorldwideRemote(j.location));
      } else if(fCountry==="United States"){
        // Match ALL US variants: USA, U.S., US, state abbrs, city names, "Remote, CA", etc.
        list=list.filter(j=>isUSLocation(j.location));
      } else {
        list=list.filter(j=>!isWorldwideRemote(j.location)&&extractCountry(j.location)===fCountry);
      }
    }

    // State filter
    if(fState!=="All"){
      list=list.filter(j=>extractState(j.location)===fState||isWorldwideRemote(j.location));
    }

    // City filter
    if(fCity.trim()){
      const fc=fCity.trim().toLowerCase();
      list=list.filter(j=>isWorldwideRemote(j.location)||j.location.toLowerCase().includes(fc));
    }

    // Job type
    if(fTypes.length) list=list.filter(j=>fTypes.includes(normalizeJobType(j.employment_type)));

    // Work mode
    if(fModes.length){
      list=list.filter(j=>{
        const isRem=j.remote||isWorldwideRemote(j.location);
        const isHyb=j.description_snippet.toLowerCase().includes("hybrid");
        if(fModes.includes("Remote")&&isRem) return true;
        if(fModes.includes("On-site")&&!isRem) return true;
        if(fModes.includes("Hybrid")&&isHyb) return true;
        return false;
      });
    }

    // Source portal filter (OR)
    if(fSources.length) list=list.filter(j=>fSources.includes(j.source));

    // Company filter — include (OR) or exclude mode
    if(fCompanies.length){
      if(excludeCompanies){
        list=list.filter(j=>!fCompanies.includes(j.company?.trim()||""));
      } else {
        list=list.filter(j=>fCompanies.includes(j.company?.trim()||""));
      }
    }

    // Skills (OR — show jobs with ANY selected skill)
    if(fSkills.length){
      list=list.filter(j=>fSkills.some(s=>
        j.tags.some(t=>t.toLowerCase()===s.toLowerCase())||
        j.description_snippet.toLowerCase().includes(s.toLowerCase())));
    }

    // Sort
    if(sortKey==="relevance")
      list.sort((a,b)=>(b.relevance??0)-(a.relevance??0));
    else if(sortKey==="auto_apply")
      list.sort((a,b)=>(supportsAutoApply(b)?1:0)-(supportsAutoApply(a)?1:0));
    else if(sortKey==="company")
      list.sort((a,b)=>a.company.localeCompare(b.company));
    else if(sortKey==="title")
      list.sort((a,b)=>a.title.localeCompare(b.title));
    else if(sortKey==="source")
      list.sort((a,b)=>a.source.localeCompare(b.source));

    return list;
  },[jobs,fCountry,fState,fCity,fTypes,fModes,fSkills,fSources,fCompanies,excludeCompanies,sortKey,hideApplied,minRelevance,appliedIds]);

  const autoApplyVisible = useMemo(()=>visibleJobs.filter(supportsAutoApply),[visibleJobs]);

  // ── selection toolbar counts (memoised so 500-job streams don't thrash) ───
  const highMatchJobs  = useMemo(()=>visibleJobs.filter(j=>(j.relevance??0)>=80),[visibleJobs]);
  const goodMatchJobs  = useMemo(()=>visibleJobs.filter(j=>(j.relevance??0)>=50),[visibleJobs]);
  const visibleBySource = useMemo(()=>{
    const m: Record<string,string[]> = {};
    for(const j of visibleJobs){ if(!m[j.source]) m[j.source]=[]; m[j.source].push(j.id); }
    return m;
  },[visibleJobs]);

  // ── background pre-optimisation: always keep top-10 visible jobs ready ────
  useEffect(()=>{
    fillPreOptRef.current = ()=>{
      if(!resumeId) return;
      const top10 = visibleJobs.slice(0,10);
      for(const job of top10){
        if(preOptCache.current.has(job.id)) continue;
        if(preOptInProgress.current.has(job.id)) continue;
        if(preOptInProgress.current.size >= 3) break;  // max 3 concurrent
        preOptInProgress.current.add(job.id);
        const desc = `${job.title} at ${job.company}\n${job.description_snippet}\nSkills: ${job.tags.join(", ")}`;
        fetch(`${API}/pipeline/optimize`,{
          method:"POST", headers:{"Content-Type":"application/json"},
          body:JSON.stringify({resume_id:resumeId, job_description:desc, target_score:95}),
        })
        .then(r=>r.ok?r.json():Promise.reject())
        .then((d:OptimizeResult)=>{
          preOptCache.current.set(job.id, d);
          setPreOptReady(prev=>new Set([...prev, job.id]));
        })
        .catch(()=>{})
        .finally(()=>{
          preOptInProgress.current.delete(job.id);
          fillPreOptRef.current();   // pick up next job when a slot opens
        });
      }
    };
    fillPreOptRef.current();
  },[visibleJobs, resumeId]);

  // ── reset ────────────────────────────────────────────────────────────────────
  function resetAll(){
    esRef.current?.close();
    saveCVSession({resumeId:"",fileName:"",step:"upload"});
    setStep("upload");setError(null);
    setFileName("");setResumeId("");setQuery("");
    setCountry("United States");setWRemote(true);setWOnsite(true);setWHybrid(true);
    setJobs([]);setStreamDone(false);
    setFCountry("All");setFState("All");setFCity("");
    setFTypes([]);setFModes([]);setFSkills([]);setFSources([]);setFCompanies([]);setExcludeCompanies(false);setSortKey("relevance");setMinRelevance(0);
    setCheckedIds(new Set());setApplyStatus({});setApplyMsg({});
    setSelectedJob(null);setScoringJobId(null);
    setOptimizeResult(null);setApplyResult(null);setApplying(false);
    setProfileModalJob(null);
    if(fileRef.current)fileRef.current.value="";
  }
  function goBack(){esRef.current?.close();const p=STEP_ORDER[STEP_ORDER.indexOf(step)-1];if(p)setStep(p);}

  function markViewed(jobId:string){
    setViewedIds(prev=>{
      if(prev.has(jobId)) return prev;
      const next=new Set(prev); next.add(jobId); saveViewedIds(next); return next;
    });
  }

  function recordApplication(job:JobItem): string {
    const appNumber = generateAppNumber();
    const salary = extractSalary(job.description_snippet);
    const rec:ApplicationRecord = {
      id: `${Date.now()}`, jobId: job.id, title: job.title, company: job.company,
      source: job.source, location: job.location, apply_url: job.apply_url,
      status:"applied", appliedAt: new Date().toISOString(), notes:"", appNumber, salary,
    };
    // Functional update — safe under concurrent parallel applies
    setApplications(prev=>{
      const updated=[rec,...prev];
      saveApplications(updated, profile.email||undefined);
      fetch(`${API}/applications/sync`,{
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({ applications: updated, user_email: profile.email }),
      }).catch(()=>{});
      return updated;
    });

    // Send confirmation email with salary if available
    if(profile.email){
      fetch(`${API}/applications/send-confirmation`,{
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({
          to_email: profile.email,
          to_name: `${profile.first_name} ${profile.last_name}`.trim() || profile.first_name,
          company: job.company,
          position: job.title,
          application_number: appNumber,
          salary,
        }),
      }).catch(()=>{});
    }
    return appNumber;
  }

  // ── file select ───────────────────────────────────────────────────────────────
  async function handleFileSelect(e:React.ChangeEvent<HTMLInputElement>){
    const file=e.target.files?.[0];if(!file)return;
    setFileName(file.name);setError(null);setExtracting(true);
    try{
      const form=new FormData();form.append("file",file);
      const r=await fetch(`${API}/pipeline/extract`,{method:"POST",body:form});
      if(r.ok){
        const d=await r.json();
        setResumeId(d.resume_id);
        setQuery(d.suggested_query);
        // Pre-fill profile from CV contact info — only overwrite blank fields
        if(d.contact){
          const c=d.contact;
          setProfile(prev=>{
            const merged:Profile={
              ...prev,
              first_name: prev.first_name||c.first_name||"",
              last_name:  prev.last_name ||c.last_name ||"",
              email:      prev.email     ||c.email     ||"",
              phone:      prev.phone     ||c.phone     ||"",
              location:   prev.location  ||c.location  ||"",
            };
            saveProfile(merged);
            return merged;
          });
        }
      }else{const d=await r.json().catch(()=>({}));setError(d.detail??`Upload failed (${r.status})`);}
    }catch(err){
      setError("Cannot reach backend — make sure it is running on "+API);
    }
    setExtracting(false);
  }

  // ── start stream ──────────────────────────────────────────────────────────────
  function startSearch(){
    if(!resumeId){setError("Please select a CV file first.");return;}
    esRef.current?.close();
    setJobs([]);setStreamDone(false);setError(null);
    preOptCache.current.clear();preOptInProgress.current.clear();setPreOptReady(new Set());
    // Pre-apply country filter to match what the user selected on the upload screen
    setFCountry(country!=="All"?country:"All");setFState("All");setFCity("");
    setFTypes([]);setFModes([]);setFSkills([]);setFSources([]);setFCompanies([]);setExcludeCompanies(false);
    setCheckedIds(new Set());setApplyStatus({});setApplyMsg({});
    setStep("results");

    const modes:string[]=[];
    if(wRemote)modes.push("remote");
    if(wOnsite)modes.push("onsite");
    if(wHybrid)modes.push("hybrid");
    const workModeParam=(modes.length===0||modes.length===3)?"all":modes.join(",");
    const isAll=country==="All";

    const params=new URLSearchParams({
      resume_id:resumeId, query,
      country:isAll?"":country,
      work_modes:workModeParam,
      limit:"500",
    });
    const es=new EventSource(`${API}/pipeline/stream-jobs?${params}`);
    esRef.current=es;
    es.onmessage=(e)=>{
      const p=JSON.parse(e.data);
      if(p.type==="job") setJobs(prev=>[...prev,p.job]);
      else{setStreamDone(true);es.close();esRef.current=null;}
    };
    es.onerror=()=>{setStreamDone(true);es.close();esRef.current=null;};
  }

  // ── quick apply ────────────────────────────────────────────────────────────────
  // Returns {success, appNum, message} so bulk apply can collect results.
  async function doQuickApply(
    job: JobItem, prof: Profile
  ): Promise<{success:boolean;appNum:string;message:string}> {
    setProfileModalJob(null);
    setApplyStatus(s=>({...s,[job.id]:"applying"}));
    setApplyMsg(m=>({...m,[job.id]:"Tailoring CV for this role…"}));
    try{
      // Step 1: Optimise CV for this specific job (use cache if ready)
      let optimizedResumeId = "";
      const cached = preOptCache.current.get(job.id);
      if(cached?.optimized_resume_id){
        optimizedResumeId = cached.optimized_resume_id;
      } else if(resumeId){
        // Wait for a free LLM slot (max LLM_MAX concurrent GPU calls)
        while(llmSlots.current >= LLM_MAX){
          await new Promise(res=>setTimeout(res,400));
        }
        llmSlots.current++;
        try{
          const optR = await fetch(`${API}/pipeline/optimize`,{
            method:"POST",headers:{"Content-Type":"application/json"},
            body:JSON.stringify({resume_id:resumeId,
              job_description:`${job.title} at ${job.company}\n${job.description_snippet}\nSkills: ${job.tags.join(", ")}`,
              target_score:95}),
          });
          if(optR.ok){
            const optD = await optR.json();
            optimizedResumeId = optD.optimized_resume_id;
            preOptCache.current.set(job.id, optD);
            setPreOptReady(prev=>new Set([...prev, job.id]));
          }
        }finally{
          llmSlots.current--;   // always release even on error
        }
      }

      // Step 2: Submit application with optimised CV
      setApplyMsg(m=>({...m,[job.id]:"Submitting application…"}));
      const platform = job.apply_url.includes("linkedin")?"linkedin":"indeed";
      const resp = await fetch(`${API}/pipeline/apply`,{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({job_url:job.apply_url,optimized_resume_id:optimizedResumeId,
          platform,headless:false,...prof,confirm_before_submit:true}),
      });
      const d:ApplyResult = await resp.json();
      if(d.success){
        const appNum = recordApplication(job);
        setApplyStatus(s=>({...s,[job.id]:"done"}));
        setApplyMsg(m=>({...m,[job.id]:`Applied · ${appNum}`}));
        return {success:true,appNum,message:`Applied · ${appNum}`};
      } else {
        setApplyStatus(s=>({...s,[job.id]:"failed"}));
        setApplyMsg(m=>({...m,[job.id]:d.message}));
        return {success:false,appNum:"",message:d.message};
      }
    }catch(e){
      const msg = String(e);
      setApplyStatus(s=>({...s,[job.id]:"failed"}));
      setApplyMsg(m=>({...m,[job.id]:msg}));
      return {success:false,appNum:"",message:msg};
    }
  }
  function handleQuickApply(job:JobItem){
    const p=loadProfile();
    if(p.first_name&&p.email&&p.phone){doQuickApply(job,p);}
    else{setProfileModalJob(job);}
  }

  // ── bulk apply: optimise CV per job → apply → send summary email ────────────
  function toggleCheck(id:string){
    setCheckedIds(prev=>{const n=new Set(prev);n.has(id)?n.delete(id):n.add(id);return n;});
  }
  function selectAllAutoApply(){
    setCheckedIds(new Set(autoApplyVisible.map(j=>j.id)));
  }
  async function applyAllChecked(){
    const prof=loadProfile();
    if(!prof.first_name||!prof.email||!prof.phone){setProfileModalJob(jobs[0]||null);return;}

    const todo=[...checkedIds]
      .map(id=>jobs.find(j=>j.id===id))
      .filter((j):j is JobItem=>!!j&&applyStatus[j.id]!=="done"&&applyStatus[j.id]!=="applying");
    if(!todo.length) return;

    setCheckedIds(new Set());
    bulkStopRef.current = false;
    setBulkApplying(true);
    setBulkProgress({current:0,total:todo.length});

    type BulkResult={title:string;company:string;success:boolean;app_number:string;message:string};

    // Run up to 3 applications in parallel; as each finishes the next starts immediately
    const CONCURRENCY = 3;
    const results:BulkResult[] = new Array(todo.length);
    let next = 0;

    const runOne = async (): Promise<void> => {
      while(next < todo.length && !bulkStopRef.current){
        const idx = next++;
        const job = todo[idx];
        const r = await doQuickApply(job, prof);
        results[idx] = {title:job.title, company:job.company,
          success:r.success, app_number:r.appNum, message:r.message};
        setBulkProgress(prev=>({...prev, current:prev.current+1}));
      }
    }

    await Promise.all(Array.from({length:Math.min(CONCURRENCY,todo.length)}, runOne));

    setBulkApplying(false);
    setBulkProgress({current:0,total:0});

    // Send summary email to the CV owner
    if(prof.email){
      fetch(`${API}/applications/bulk-summary`,{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({
          to_email:prof.email,
          to_name:`${prof.first_name} ${prof.last_name}`.trim()||prof.first_name,
          results,
        }),
      }).catch(()=>{});
    }
  }

  // ── optimize + full apply ──────────────────────────────────────────────────────
  async function handleOptimize(job:JobItem){
    setSelectedJob(job);setError(null);setScoringJobId(job.id);
    // Instant path — use pre-optimised result if available
    const cached = preOptCache.current.get(job.id);
    if(cached){
      setOptimizeResult(cached);
      setJobs(prev=>prev.map(j=>j.id===job.id?{...j,ats_score:cached.original_ats_score}:j));
      setStep("optimize");
      setScoringJobId(null);
      return;
    }
    try{
      const r=await fetch(`${API}/pipeline/optimize`,{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({resume_id:resumeId,
          job_description:`${job.title} at ${job.company}\n${job.description_snippet}\nSkills: ${job.tags.join(", ")}`,
          target_score:95}),
      });
      if(r.status===404){
        // Session expired — clear saved resumeId and ask user to re-upload
        saveCVSession({resumeId:"",fileName:"",step:"upload"});
        setResumeId(""); setFileName(""); setStep("upload");
        setError("Your CV session expired. Please re-upload your CV to continue.");
        setScoringJobId(null); return;
      }
      if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail??r.statusText);
      const d:OptimizeResult=await r.json();
      setOptimizeResult(d);
      setJobs(prev=>prev.map(j=>j.id===job.id?{...j,ats_score:d.original_ats_score}:j));
      setStep("optimize");
    }catch(e){setError(e instanceof Error?e.message:"Unknown error");}
    setScoringJobId(null);
  }

  async function handleApply(){
    if(!optimizeResult||!selectedJob)return;
    setApplying(true);setError(null);
    try{
      const r=await fetch(`${API}/pipeline/apply`,{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({job_url:selectedJob.apply_url,
          optimized_resume_id:optimizeResult.optimized_resume_id,
          platform:selectedJob.apply_url.includes("linkedin")?"linkedin":"indeed",
          headless:false,...profile}),
      });
      if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail??r.statusText);
      const d:ApplyResult=await r.json();
      if(d.success){
        const appNum = recordApplication(selectedJob);
        setApplyResult({...d, message: d.message + ` · ${appNum}`});
      } else {
        setApplyResult(d);
      }
    }catch(e){setError(e instanceof Error?e.message:"Unknown error");}
    setApplying(false);
  }

  const toggleChip=(arr:string[],setArr:(v:string[])=>void,v:string)=>
    setArr(arr.includes(v)?arr.filter(x=>x!==v):[...arr,v]);

  // ── render ────────────────────────────────────────────────────────────────────
  return (<>
  <style>{`
    @keyframes spin{to{transform:rotate(360deg)}}
    @keyframes spin-rev{to{transform:rotate(-360deg)}}
    @keyframes fadeIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}
    @keyframes loadBar{0%,100%{width:20%;margin-left:0}50%{width:55%;margin-left:22%}}
    @keyframes pulse{0%,100%{opacity:.3;transform:scale(1)}50%{opacity:1;transform:scale(1.3)}}
    @keyframes glow{0%,100%{box-shadow:0 0 0 8px rgba(99,102,241,.12),0 0 0 16px rgba(99,102,241,.06)}50%{box-shadow:0 0 0 12px rgba(99,102,241,.2),0 0 0 24px rgba(99,102,241,.1)}}
    @keyframes rainbow-shift{0%{background-position:0% 50%}50%{background-position:100% 50%}100%{background-position:0% 50%}}
    .rainbow-text{
      background:linear-gradient(270deg,#ff0000,#ff7700,#ffff00,#00ff00,#0099ff,#6600ff,#ff00ff,#ff0000);
      background-size:400% 400%;
      -webkit-background-clip:text;
      -webkit-text-fill-color:transparent;
      background-clip:text;
      animation:rainbow-shift 3s ease infinite;
    }
    .app-status{display:inline-block;padding:3px 10px;border-radius:99px;font-size:11px;font-weight:700;letter-spacing:.02em}
    .status-applied{background:#dbeafe;color:#1d4ed8}
    .status-reviewing{background:#fef3c7;color:#92400e}
    .status-interview{background:#d1fae5;color:#065f46}
    .status-offer{background:#bbf7d0;color:#14532d}
    .status-rejected{background:#fee2e2;color:#dc2626}
  `}</style>

  {/* ── Application Detail Modal ── */}
  {detailApp&&(
    <div style={{position:"fixed",inset:0,background:"rgba(15,23,42,.55)",zIndex:600,
      display:"flex",alignItems:"center",justifyContent:"center",padding:16,
      backdropFilter:"blur(4px)"}}
      onClick={()=>setDetailApp(null)}>
      <div onClick={e=>e.stopPropagation()}
        style={{background:"#fff",borderRadius:20,padding:28,width:"100%",maxWidth:480,
          boxShadow:"0 24px 64px rgba(0,0,0,.25)",animation:"fadeIn .2s ease"}}>
        {/* Header */}
        <div style={{display:"flex",alignItems:"flex-start",justifyContent:"space-between",marginBottom:20}}>
          <div>
            <div style={{fontSize:10,fontWeight:700,color:"#94a3b8",textTransform:"uppercase",letterSpacing:".08em",marginBottom:4}}>
              Application Record
            </div>
            <div style={{
              display:"inline-flex",alignItems:"center",gap:7,
              background:"linear-gradient(135deg,#6366f1,#818cf8)",
              color:"#fff",borderRadius:10,padding:"7px 16px",
              fontWeight:900,fontSize:18,letterSpacing:".06em",
              boxShadow:"0 4px 16px rgba(99,102,241,.35)",
            }}>
              <i className="fa-solid fa-hashtag" style={{fontSize:14}}/>
              {detailApp.appNumber}
            </div>
          </div>
          <button onClick={()=>setDetailApp(null)}
            style={{border:"none",background:"#f1f5f9",borderRadius:8,
              width:32,height:32,cursor:"pointer",fontSize:16,color:"#64748b",
              display:"flex",alignItems:"center",justifyContent:"center"}}>
            <i className="fa-solid fa-xmark"/>
          </button>
        </div>

        {/* Details grid */}
        <div style={{display:"grid",gap:12,marginBottom:20}}>
          {[
            {icon:"fa-briefcase",    label:"Position", value:detailApp.title},
            {icon:"fa-building",     label:"Company",  value:detailApp.company},
            {icon:"fa-location-dot", label:"Location", value:detailApp.location||"—"},
            {icon:"fa-globe",        label:"Source",   value:detailApp.source},
            {icon:"fa-calendar",     label:"Applied",  value:new Date(detailApp.appliedAt).toLocaleDateString("en-US",{weekday:"long",year:"numeric",month:"long",day:"numeric"})},
            ...(detailApp.salary ? [{icon:"fa-money-bill-wave", label:"Salary", value:detailApp.salary}] : []),
          ].map(({icon,label,value})=>(
            <div key={label} style={{display:"flex",alignItems:"center",gap:12,
              padding:"10px 14px",background:"#f8fafc",borderRadius:10,border:"1px solid #f1f5f9"}}>
              <i className={`fa-solid ${icon}`} style={{width:16,textAlign:"center",color:"#6366f1",flexShrink:0}}/>
              <div style={{flex:1,minWidth:0}}>
                <div style={{fontSize:10,color:"#94a3b8",fontWeight:700,textTransform:"uppercase",letterSpacing:".06em"}}>{label}</div>
                <div style={{fontSize:14,fontWeight:600,color:"#0f172a",marginTop:1}}>{value}</div>
              </div>
            </div>
          ))}

          {/* Status selector */}
          <div style={{padding:"10px 14px",background:"#f8fafc",borderRadius:10,border:"1px solid #f1f5f9"}}>
            <div style={{fontSize:10,color:"#94a3b8",fontWeight:700,textTransform:"uppercase",letterSpacing:".06em",marginBottom:6}}>
              <i className="fa-solid fa-chart-simple" style={{marginRight:5,color:"#6366f1"}}/>Status
            </div>
            <select value={detailApp.status}
              onChange={e=>{
                const updated=applications.map(a=>a.id===detailApp.id?{...a,status:e.target.value as ApplicationRecord["status"]}:a);
                setApplications(updated);saveApplications(updated, profile.email||undefined);
                setDetailApp({...detailApp,status:e.target.value as ApplicationRecord["status"]});
              }}
              style={{width:"100%",padding:"8px 10px",borderRadius:8,border:"1.5px solid #e2e8f0",
                fontSize:14,fontWeight:600,background:"#fff",cursor:"pointer",outline:"none"}}>
              <option value="applied">Applied</option>
              <option value="reviewing">Reviewing</option>
              <option value="interview">Interview 🎉</option>
              <option value="offer">Offer 🎊</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>

          {/* Notes */}
          <div style={{padding:"10px 14px",background:"#f8fafc",borderRadius:10,border:"1px solid #f1f5f9"}}>
            <div style={{fontSize:10,color:"#94a3b8",fontWeight:700,textTransform:"uppercase",letterSpacing:".06em",marginBottom:6}}>
              <i className="fa-solid fa-note-sticky" style={{marginRight:5,color:"#6366f1"}}/>Notes
            </div>
            <textarea value={detailApp.notes} rows={3}
              placeholder="Add notes about this application…"
              onChange={e=>{
                const updated=applications.map(a=>a.id===detailApp.id?{...a,notes:e.target.value}:a);
                setApplications(updated);saveApplications(updated, profile.email||undefined);
                setDetailApp({...detailApp,notes:e.target.value});
              }}
              style={{width:"100%",border:"1.5px solid #e2e8f0",borderRadius:8,padding:"8px 10px",
                fontSize:13,resize:"vertical",outline:"none",fontFamily:"inherit"}}/>
          </div>
        </div>

        {/* Actions */}
        <div style={{display:"flex",gap:8}}>
          <a href={detailApp.apply_url} target="_blank" rel="noreferrer"
            className="btn btn-primary" style={{flex:1,fontSize:13,textDecoration:"none",justifyContent:"center"}}>
            <i className="fa-solid fa-arrow-up-right-from-square" style={{marginRight:6}}/>
            Open Job Posting
          </a>
          <button className="btn btn-outline" style={{fontSize:13}}
            onClick={()=>setDetailApp(null)}>
            Close
          </button>
        </div>
      </div>
    </div>
  )}

  {profileModalJob&&(
    <ProfileModal onSave={p=>{setProfile(p);doQuickApply(profileModalJob,p);}}
      onCancel={()=>setProfileModalJob(null)}/>
  )}

  <div className="shell">
    {/* ── Global header ── */}
    <div style={{display:"flex",justifyContent:"space-between",alignItems:"center",marginBottom:18,
      background:"rgba(255,255,255,.85)",backdropFilter:"blur(12px)",WebkitBackdropFilter:"blur(12px)",
      border:"1px solid rgba(226,232,240,.9)",borderRadius:16,padding:"12px 18px",
      boxShadow:"0 4px 24px rgba(99,102,241,.07)"}}>
      <div style={{display:"flex",alignItems:"center",gap:12}}>
        <div style={{width:38,height:38,borderRadius:11,background:"linear-gradient(135deg,#6366f1,#818cf8)",
          display:"flex",alignItems:"center",justifyContent:"center",flexShrink:0,
          boxShadow:"0 4px 14px rgba(99,102,241,.4)"}}>
          <i className="fa-solid fa-bullseye" style={{fontSize:18,color:"#fff"}}/>
        </div>
        <div>
          <h1 style={{fontSize:18,fontWeight:800,letterSpacing:"-0.02em",
            background:"linear-gradient(135deg,#0f172a,#4f46e5)",WebkitBackgroundClip:"text",
            WebkitTextFillColor:"transparent",backgroundClip:"text"}}>CareerCopilot AI</h1>
          <p style={{color:"#94a3b8",fontSize:11,marginTop:1,fontWeight:500}}>
            <i className="fa-solid fa-magnifying-glass" style={{marginRight:4}}/>Search 17+ portals ·{" "}
            <i className="fa-solid fa-wand-magic-sparkles" style={{marginRight:4}}/>AI Optimize ·{" "}
            <i className="fa-solid fa-paper-plane" style={{marginRight:4}}/>Auto-Apply
          </p>
        </div>
      </div>
      <div style={{display:"flex",gap:8,alignItems:"center"}}>
        {/* Keyboard hint */}
        <span style={{fontSize:11,color:"#cbd5e1",padding:"3px 8px",border:"1px solid #f1f5f9",
          borderRadius:6,display:"none"}} className="kb-hint">
          <kbd style={{fontFamily:"monospace"}}>Alt+H</kbd> Home · <kbd style={{fontFamily:"monospace"}}>Alt+A</kbd> Apps · <kbd style={{fontFamily:"monospace"}}>Esc</kbd> Back
        </span>
        <button onClick={()=>setStep("applications")} tabIndex={0}
          aria-label={`Applications (${applications.length})`} title="Alt+A"
          style={{padding:"7px 14px",borderRadius:10,fontSize:13,fontWeight:600,cursor:"pointer",
            background:step==="applications"?"linear-gradient(135deg,#6366f1,#818cf8)":"#fff",
            color:step==="applications"?"#fff":"#6366f1",
            border:"1.5px solid "+(step==="applications"?"transparent":"#c7d2fe"),
            boxShadow:step==="applications"?"0 4px 12px rgba(99,102,241,.3)":"none",
            transition:"all .15s",position:"relative"}}>
          <i className="fa-solid fa-briefcase" style={{marginRight:6}}/>Applications
          {applications.length>0&&(
            <span style={{position:"absolute",top:-7,right:-7,background:"#ef4444",color:"#fff",
              borderRadius:99,fontSize:10,fontWeight:800,padding:"1px 6px",minWidth:18,textAlign:"center",
              boxShadow:"0 2px 6px rgba(239,68,68,.4)"}}>
              {applications.length}
            </span>
          )}
        </button>
        {step!=="upload"&&step!=="applications"&&(
          <button onClick={resetAll} tabIndex={0} title="Alt+H"
            style={{padding:"7px 13px",background:"#f8fafc",
            border:"1.5px solid #e2e8f0",borderRadius:10,fontSize:13,color:"#475569",cursor:"pointer",
            fontWeight:600,transition:"all .15s",display:"flex",alignItems:"center",gap:6}}>
            <i className="fa-solid fa-house"/>Home</button>
        )}
      </div>
    </div>

    {step!=="upload"&&step!=="applications"&&
      <Nav step={step} onBack={goBack} onHome={resetAll} appCount={applications.length}/>}
    {error&&<div className="error">⚠ {error}</div>}

    {/* ══ STEP 1: UPLOAD ══ */}
    {step==="upload"&&(
      <div className="card">
        <h2>Upload your CV</h2>
        <div className={`upload-zone${fileName?" active":""}`}
          onClick={()=>fileRef.current?.click()}
          onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();fileRef.current?.click();}}}
          tabIndex={0} role="button" aria-label="Upload CV file">
          <div style={{fontSize:32,marginBottom:8,color:fileName?"#16a34a":"#6366f1"}}>
            {fileName
              ?<i className="fa-solid fa-circle-check"/>
              :<i className="fa-solid fa-cloud-arrow-up"/>}
          </div>
          {extracting
            ?<div style={{display:"flex",alignItems:"center",justifyContent:"center",gap:6,fontWeight:600}}><Spinner/>Reading CV…</div>
            :<>
              <div style={{fontWeight:700,marginBottom:4,fontSize:14}}>{fileName||"Click or press Enter to upload your CV"}</div>
              {fileName
                ?<div style={{fontSize:12,color:"#16a34a",fontWeight:600,display:"flex",alignItems:"center",gap:4,justifyContent:"center"}}>
                   <i className="fa-solid fa-rotate-left"/>Restored from last session · click to change
                 </div>
                :<div style={{color:"#94a3b8",fontSize:12}}>
                   <i className="fa-regular fa-file-pdf" style={{marginRight:4}}/>PDF or{" "}
                   <i className="fa-regular fa-file-word" style={{marginRight:4}}/>DOCX · max 10 MB
                 </div>}
            </>}
          <input ref={fileRef} type="file" accept=".pdf,.docx" style={{display:"none"}} onChange={handleFileSelect}/>
        </div>
        <div style={{marginTop:16}}>
          <div style={{display:"flex",gap:10,marginBottom:12}}>
            <div style={{flex:2}}>
              <label className="fl">
                Job titles / keywords {extracting?"(extracting…)":"(auto-filled from CV)"}
                <span style={{fontWeight:400,color:"#94a3b8",marginLeft:6}}>— separate multiple with commas</span>
              </label>
              <input type="text"
                placeholder="e.g. Python, React, AWS, Machine Learning"
                value={query} onChange={e=>setQuery(e.target.value)}
                onKeyDown={e=>{ if(e.key==="Enter"&&fileName&&!extracting) startSearch(); }}
                aria-label="Job keywords or skills"/>
            </div>
            <div style={{flex:1}}>
              <SearchSelect label="Country" value={country} options={COUNTRIES} onChange={setCountry}/>
            </div>
          </div>
          {/* Work mode — completely separate row */}
          <div style={{marginBottom:14}}>
            <label className="fl">Work mode</label>
            <div style={{display:"flex",gap:8,flexWrap:"wrap",marginTop:4}}>
              {([
                {k:"remote",label:"🌐 Remote",   state:wRemote, set:setWRemote},
                {k:"onsite",label:"🏢 On-site",  state:wOnsite, set:setWOnsite},
                {k:"hybrid",label:"🔀 Hybrid",   state:wHybrid, set:setWHybrid},
              ] as const).map(({k,label,state,set})=>(
                <div key={k} className={`wmode-chip${state?" on":""}`}
                  onClick={()=>set((s:boolean)=>!s)}>
                  <span>{state?"☑":"☐"}</span>{label}
                </div>
              ))}
              <span style={{fontSize:12,color:"#94a3b8",display:"flex",alignItems:"center",marginLeft:2}}>
                {!wRemote&&!wOnsite&&!wHybrid?"(all modes searched)":""}
              </span>
            </div>
          </div>
          <button className="btn btn-primary" style={{width:"100%",padding:12,fontSize:14}}
            disabled={!fileName||extracting} onClick={startSearch} tabIndex={0}
            aria-label="Start job search across 17 portals">
            {extracting
              ?<><Spinner/>Reading CV…</>
              :<><i className="fa-solid fa-bullseye" style={{marginRight:7}}/>Find My Dream Job</>}
          </button>
          <div style={{marginTop:8,fontSize:11,color:"#94a3b8",textAlign:"center",lineHeight:1.7}}>
            <i className="fa-brands fa-linkedin" style={{marginRight:3,color:"#0077b5"}}/>Indeed ·{" "}
            <i className="fa-brands fa-google" style={{marginRight:3,color:"#4285F4"}}/>Google · Amazon · Apple · Microsoft · Meta · NVIDIA ·
            OpenAI · Anthropic · DeepMind · Hugging Face · Cohere · Mistral AI · xAI ·
            Scale AI · Databricks · Perplexity · ElevenLabs · Runway · Midjourney ·
            Greenhouse · Lever · Dice · ZipRecruiter · Remotive · RemoteOK · AIjobs.net ·
            Himalayas · The Muse · Jobicy · WeWorkRemotely · Adzuna · USAJobs · Arbeitnow
            <br/><strong style={{color:"#6366f1"}}>
              <i className="fa-solid fa-wand-magic-sparkles" style={{marginRight:4}}/>AI generates related search terms for broader coverage
            </strong>
          </div>
          <div style={{marginTop:10,padding:"8px 12px",background:"#f8fafc",borderRadius:8,
            border:"1px solid #f1f5f9",fontSize:11,color:"#94a3b8",display:"flex",gap:12,flexWrap:"wrap",justifyContent:"center"}}>
            <span><kbd style={{fontFamily:"monospace",background:"#fff",border:"1px solid #e2e8f0",borderRadius:3,padding:"1px 5px"}}>Alt+H</kbd> Home</span>
            <span><kbd style={{fontFamily:"monospace",background:"#fff",border:"1px solid #e2e8f0",borderRadius:3,padding:"1px 5px"}}>Alt+A</kbd> Applications</span>
            <span><kbd style={{fontFamily:"monospace",background:"#fff",border:"1px solid #e2e8f0",borderRadius:3,padding:"1px 5px"}}>Esc</kbd> Go back</span>
            <span><kbd style={{fontFamily:"monospace",background:"#fff",border:"1px solid #e2e8f0",borderRadius:3,padding:"1px 5px"}}>Enter</kbd> on upload zone</span>
            <span><kbd style={{fontFamily:"monospace",background:"#fff",border:"1px solid #e2e8f0",borderRadius:3,padding:"1px 5px"}}>Tab</kbd> Navigate</span>
          </div>
        </div>
      </div>
    )}

    {/* ══ STEP 2: RESULTS ══ */}
    {step==="results"&&(
      <div>
        {/* ── Full loading experience — only until first job arrives ── */}
        {!streamDone&&jobs.length===0&&(
          <SearchLoadingBanner jobCount={0} query={query}/>
        )}

        {/* ── Slim live strip — once jobs are streaming in ── */}
        {!streamDone&&jobs.length>0&&(
          <LiveSearchStrip jobCount={jobs.length}/>
        )}

        {/* ── Main results UI — always visible (jobs stream in live) ── */}
        <div style={{animation:"fadeIn .3s ease"}}>
        {/* Top bar */}
        <div className="card" style={{padding:"10px 15px",marginBottom:8}}>
          <div style={{display:"flex",justifyContent:"space-between",alignItems:"center",flexWrap:"wrap",gap:8}}>
            <div style={{display:"flex",alignItems:"center",gap:8,flexWrap:"wrap"}}>
              {!streamDone
                ?<span style={{display:"flex",alignItems:"center",gap:6,fontWeight:600}}>
                   <Spinner/>Searching: {query.split(",").map(q=>q.trim()).filter(Boolean).map((q,i)=>(
                     <span key={i} style={{background:"#eef2ff",color:"#4f46e5",borderRadius:4,
                       padding:"1px 6px",fontSize:11,fontWeight:700}}>{q}</span>
                   ))}</span>
                :<strong>{visibleJobs.length}/{jobs.length} jobs shown</strong>}
              {jobs.length>0&&!streamDone&&
                <span style={{color:"#64748b",fontSize:12}}>{jobs.length} loaded…</span>}
            </div>
            <div style={{display:"flex",gap:6,alignItems:"center",flexWrap:"wrap"}}>
              <span style={{fontSize:12,color:"#64748b"}}>Sort:</span>
              <select value={sortKey} onChange={e=>setSortKey(e.target.value as SortKey)}
                style={{border:"1.5px solid #e2e8f0",borderRadius:7,padding:"4px 9px",
                  fontSize:13,background:"#f8fafc",cursor:"pointer",outline:"none"}}>
                <option value="relevance">★ Relevance</option>
                <option value="auto_apply">⚡ Auto-apply first</option>
                <option value="company">Company A–Z</option>
                <option value="title">Title A–Z</option>
                <option value="source">Portal</option>
              </select>
              <div className="check-row" style={{margin:0}}>
                <input type="checkbox" checked={hideApplied}
                  onChange={e=>setHideApplied(e.target.checked)} style={{width:"auto"}}/>
                <label style={{fontSize:12,color:"#64748b",margin:0}}>Hide applied</label>
              </div>
              <button className="btn btn-primary" style={{fontSize:12,padding:"5px 12px"}}
                onClick={startSearch} tabIndex={0}>
                <i className="fa-solid fa-rotate-right" style={{marginRight:5}}/>Re-search</button>
            </div>
          </div>
        </div>

        {!streamDone&&<div className="load-bar"><div className="load-bar-fill"/></div>}

        {/* ── Smart Selection Toolbar ── */}
        {jobs.length>0&&(
          <div className="card" style={{padding:"12px 14px",marginBottom:8}}>
            {/* Preset selection chips */}
            <div style={{display:"flex",alignItems:"center",gap:6,flexWrap:"wrap"}}>
              <span style={{fontSize:11,fontWeight:700,color:"#64748b",textTransform:"uppercase",
                letterSpacing:".07em",marginRight:2,flexShrink:0,display:"flex",alignItems:"center",gap:4}}>
                <i className="fa-solid fa-table-cells-large" style={{color:"#6366f1"}}/>Select:
              </span>

              {/* All visible */}
              <button className="btn btn-outline" style={{fontSize:11,padding:"3px 10px"}}
                onClick={()=>setCheckedIds(new Set(visibleJobs.map(j=>j.id)))}>
                All visible ({visibleJobs.length})
              </button>

              {/* Auto-Apply eligible */}
              {autoApplyVisible.length>0&&(
                <button className="btn btn-outline"
                  style={{fontSize:11,padding:"3px 10px",borderColor:"#f59e0b",color:"#b45309"}}
                  onClick={selectAllAutoApply}>
                  <i className="fa-solid fa-bolt" style={{marginRight:3}}/>Auto-Apply ({autoApplyVisible.length})
                </button>
              )}

              {/* High match ≥ 80 */}
              {highMatchJobs.length>0&&(
                <button className="btn btn-outline"
                  style={{fontSize:11,padding:"3px 10px",borderColor:"#d97706",color:"#92400e"}}
                  onClick={()=>setCheckedIds(new Set(highMatchJobs.map(j=>j.id)))}>
                  ★ High match ({highMatchJobs.length})
                </button>
              )}

              {/* Good match ≥ 50 */}
              {goodMatchJobs.length>0&&(
                <button className="btn btn-outline"
                  style={{fontSize:11,padding:"3px 10px",borderColor:"#6366f1",color:"#4f46e5"}}
                  onClick={()=>setCheckedIds(new Set(goodMatchJobs.map(j=>j.id)))}>
                  Good match+ ({goodMatchJobs.length})
                </button>
              )}

              {/* Per-source buttons — top 6 sources with ≥ 1 visible job */}
              {sourceCounts
                .filter(([src])=>(visibleBySource[src]?.length??0)>0)
                .slice(0,6)
                .map(([src])=>{
                  const ids = visibleBySource[src] ?? [];
                  const cnt = ids.length;
                  const col=SOURCE_COLORS[src]??"#64748b";
                  return (
                    <button key={src} className="btn btn-outline"
                      style={{fontSize:11,padding:"3px 10px",
                        borderColor:col,color:col,background:col+"18"}}
                      title={`Select all ${src} jobs`}
                      onClick={()=>setCheckedIds(new Set(ids))}>
                      {src} ({cnt})
                    </button>
                  );
                })}

              {/* Clear */}
              {checkedIds.size>0&&(
                <button onClick={()=>setCheckedIds(new Set())}
                  style={{fontSize:11,color:"#94a3b8",background:"none",
                    border:"1px solid #e2e8f0",borderRadius:99,padding:"3px 10px",cursor:"pointer",marginLeft:2}}>
                  ✕ Clear
                </button>
              )}
            </div>

            {/* Apply row — shown when jobs selected or bulk applying */}
            {(checkedIds.size>0||bulkApplying)&&(
              <div style={{marginTop:10,padding:"10px 14px",
                background:"linear-gradient(135deg,#fffbeb,#fef9c3)",
                borderRadius:9,border:"1px solid #fde68a",
                display:"flex",alignItems:"center",gap:10,flexWrap:"wrap"}}>
                {bulkApplying?(
                  <>
                    <Spinner size={14}/>
                    <div style={{flex:1,minWidth:180}}>
                      <div style={{fontSize:13,fontWeight:700,color:"#92400e",marginBottom:5}}>
                        {bulkProgress.current}/{bulkProgress.total} done — up to 3 applying in parallel…
                      </div>
                      <div style={{height:5,background:"#fde68a",borderRadius:99,overflow:"hidden"}}>
                        <div style={{height:"100%",borderRadius:99,
                          background:"linear-gradient(90deg,#f59e0b,#d97706)",
                          width:`${bulkProgress.total?Math.round(bulkProgress.current/bulkProgress.total*100):0}%`,
                          transition:"width .5s ease"}}/>
                      </div>
                    </div>
                    <span style={{fontSize:11,color:"#b45309",fontWeight:600,flexShrink:0}}>
                      {bulkProgress.total-bulkProgress.current} left
                    </span>
                    <button
                      onClick={()=>{bulkStopRef.current=true;}}
                      style={{flexShrink:0,padding:"4px 12px",borderRadius:8,border:"1.5px solid #dc2626",
                        background:"#fff",color:"#dc2626",fontWeight:700,fontSize:12,cursor:"pointer",
                        display:"flex",alignItems:"center",gap:4}}
                      title="Stop after current jobs finish">
                      <i className="fa-solid fa-stop"/>Stop
                    </button>
                  </>
                ):(
                  <>
                    <i className="fa-solid fa-layer-group" style={{color:"#f59e0b",fontSize:15,flexShrink:0}}/>
                    <span style={{fontSize:13,fontWeight:700,color:"#92400e"}}>
                      {checkedIds.size} job{checkedIds.size!==1?"s":""} selected
                    </span>
                    <button onClick={applyAllChecked} className="btn btn-amber"
                      style={{fontSize:13,padding:"6px 18px",fontWeight:700}}>
                      <i className="fa-solid fa-bolt" style={{marginRight:6}}/>Apply all ({checkedIds.size})
                    </button>
                    <span style={{fontSize:11,color:"#b45309",opacity:.75,flex:1}}>
                      CV is tailored to each job · you'll get a results email when done
                    </span>
                  </>
                )}
              </div>
            )}
          </div>
        )}

        {/* ── Analysis bar ── */}
        {jobs.length>0&&(
          <div className="card" style={{padding:"13px 15px",marginBottom:8}}>
            {/* Min relevance slider */}
            {(()=>{
              const matchCount = minRelevance===0
                ? jobs.length
                : jobs.filter(j=>(j.relevance??0)>=minRelevance).length;
              const pct = minRelevance / 95; // 0-1 position along track
              return (
                <div style={{marginBottom:16}}>
                  <div style={{display:"flex",alignItems:"center",gap:10,marginBottom:8,flexWrap:"wrap"}}>
                    <div className="sec-label" style={{margin:0,whiteSpace:"nowrap"}}>
                      <i className="fa-solid fa-star" style={{marginRight:4,color:"#f59e0b"}}/>MIN MATCH
                    </div>
                    <span style={{fontWeight:800,fontSize:15,color:"#4f46e5",minWidth:38}}>
                      {minRelevance===0?"All":minRelevance+"%"}
                    </span>
                    <span style={{fontSize:12,color:"#64748b",
                      background:"#f1f5f9",borderRadius:99,padding:"2px 9px",fontWeight:600}}>
                      {matchCount} / {jobs.length} jobs
                    </span>
                    {minRelevance>0&&(
                      <button onClick={()=>setMinRelevance(0)}
                        style={{fontSize:11,color:"#94a3b8",background:"none",cursor:"pointer",
                          padding:"2px 7px",borderRadius:4,border:"1px solid #e2e8f0"}}
                        onMouseEnter={e=>{e.currentTarget.style.color="#6366f1";e.currentTarget.style.borderColor="#6366f1";}}
                        onMouseLeave={e=>{e.currentTarget.style.color="#94a3b8";e.currentTarget.style.borderColor="#e2e8f0";}}>
                        Show all
                      </button>
                    )}
                  </div>
                  {/* slider track + labels */}
                  <div style={{position:"relative",paddingBottom:20}}>
                    <input type="range" min={0} max={95} step={5} value={minRelevance}
                      list="relevance-ticks"
                      onChange={e=>setMinRelevance(Number(e.target.value))}
                      style={{width:"100%",accentColor:"#6366f1",cursor:"pointer"}}
                      aria-label="Minimum relevance score filter"
                      aria-valuenow={minRelevance} aria-valuemin={0} aria-valuemax={95}/>
                    <datalist id="relevance-ticks">
                      {Array.from({length:20},(_,i)=>i*5).map(v=>(
                        <option key={v} value={v}/>
                      ))}
                    </datalist>
                    {/* Live bubble above thumb */}
                    {minRelevance>0&&(
                      <div style={{
                        position:"absolute",top:-26,
                        left:`calc(${pct*100}% - ${pct*20}px)`,
                        background:"#6366f1",color:"#fff",
                        fontSize:10,fontWeight:800,
                        padding:"2px 6px",borderRadius:6,
                        pointerEvents:"none",whiteSpace:"nowrap",
                        transition:"left .05s",
                      }}>
                        {minRelevance}
                      </div>
                    )}
                    {/* numeric labels at every 5 */}
                    <div style={{position:"absolute",bottom:0,left:0,right:0,
                      display:"flex",justifyContent:"space-between",pointerEvents:"none"}}>
                      {Array.from({length:20},(_,i)=>i*5).map(v=>(
                        <span key={v} style={{
                          fontSize:9,
                          color: v===minRelevance?"#4f46e5":v<minRelevance?"#a5b4fc":"#d1d5db",
                          fontWeight: v===minRelevance?800:400,
                          transition:"color .1s",
                          textAlign:"center",
                          width:`${100/19}%`,
                          lineHeight:1,
                          userSelect:"none",
                        }}>
                          {v}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              );
            })()}
            {/* Countries */}
            {countryCounts.length>0&&(
              <div style={{marginBottom:11}}>
                <div className="sec-label">🌍 Country</div>
                <ChipRow
                  items={[{value:"All",label:"All"},...countryCounts.map(([c,n])=>({value:c,label:c,count:n}))]}
                  selected={fCountry==="All"?["All"]:[fCountry]}
                  onToggle={v=>{setFCountry(v==="All"||v===fCountry?"All":v);setFState("All");}}
                  color="#4f46e5" singleSelect limit={15}/>
                {fCountry==="United States"&&(
                  <p style={{fontSize:11,color:"#94a3b8",marginTop:4}}>
                    Showing jobs in the US — all abbreviations matched (USA, U.S., state codes, cities).
                    Multi-region listings (Americas + Europe, etc.) are excluded.
                  </p>
                )}
              </div>
            )}
            {/* States */}
            {fCountry!=="All"&&stateCounts.length>0&&(
              <div style={{marginBottom:11}}>
                <div className="sec-label">📍 State — {fCountry}</div>
                <ChipRow
                  items={[{value:"All",label:"All states"},...stateCounts.map(([s,n])=>({value:s,label:s,count:n}))]}
                  selected={fState==="All"?["All"]:[fState]}
                  onToggle={v=>setFState(v==="All"||v===fState?"All":v)}
                  color="#0ea5e9" singleSelect limit={20}/>
                <div style={{marginTop:6,display:"flex",alignItems:"center",gap:6}}>
                  <span style={{fontSize:12,color:"#64748b"}}>City:</span>
                  <input type="text" placeholder="Filter by city…" value={fCity}
                    onChange={e=>setFCity(e.target.value)}
                    style={{width:160,padding:"4px 8px",fontSize:13,borderRadius:6}}/>
                  {fCity&&<button onClick={()=>setFCity("")}
                    style={{fontSize:12,color:"#ef4444",background:"none",border:"none",cursor:"pointer"}}>✕</button>}
                </div>
              </div>
            )}
            {/* Job type */}
            {typeCounts.length>0&&(
              <div style={{marginBottom:11}}>
                <div className="sec-label">💼 Job type</div>
                <ChipRow items={typeCounts.map(([t,n])=>({value:t,label:t,count:n}))}
                  selected={fTypes} onToggle={v=>toggleChip(fTypes,setFTypes,v)} color="#7c3aed"/>
              </div>
            )}
            {/* Work mode */}
            {(modeCounts.Remote>0||modeCounts["On-site"]>0)&&(
              <div style={{marginBottom:11}}>
                <div className="sec-label">🏢 Work mode</div>
                <ChipRow items={Object.entries(modeCounts).filter(([,n])=>n>0).map(([m,n])=>({value:m,label:m,count:n}))}
                  selected={fModes} onToggle={v=>toggleChip(fModes,setFModes,v)} color="#0ea5e9"/>
              </div>
            )}
            {/* Source / Portal */}
            {sourceCounts.length>0&&(
              <div style={{marginBottom:11}}>
                <div className="sec-label">
                  <i className="fa-solid fa-globe" style={{marginRight:4}}/>Source / Portal
                </div>
                <div style={{display:"flex",gap:5,flexWrap:"wrap"}}>
                  {sourceCounts.map(([src,count])=>{
                    const on=fSources.includes(src);
                    const color=SOURCE_COLORS[src]??"#64748b";
                    return (
                      <button key={src} onClick={()=>toggleChip(fSources,setFSources,src)}
                        tabIndex={0} aria-pressed={on}
                        style={{display:"inline-flex",alignItems:"center",gap:5,
                          padding:"4px 11px",borderRadius:99,fontSize:12,cursor:"pointer",border:"none",
                          background: on ? color : "#f1f5f9",
                          color: on ? "#fff" : "#475569",
                          outline: on ? `2px solid ${color}` : "2px solid transparent",
                          fontWeight: on ? 700 : 500,
                          boxShadow: on ? `0 2px 8px ${color}44` : "none",
                          transition:"all .12s"}}>
                        <span style={{width:7,height:7,borderRadius:99,flexShrink:0,
                          background: on ? "rgba(255,255,255,.6)" : color,display:"inline-block"}}/>
                        {src}
                        <span style={{opacity:.65,fontSize:11}}>({count})</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
            {/* Companies */}
            {companyCounts.length>0&&(
              <div style={{marginBottom:11}}>
                <div style={{display:"flex",alignItems:"center",gap:8,marginBottom:6,flexWrap:"wrap"}}>
                  <div className="sec-label" style={{margin:0}}>
                    <i className="fa-solid fa-building" style={{marginRight:4}}/>Companies
                  </div>
                  {/* Include / Exclude toggle */}
                  <div style={{display:"flex",borderRadius:99,overflow:"hidden",border:"1.5px solid #e2e8f0",
                    fontSize:11,fontWeight:700}}>
                    {[{label:"Include",val:false},{label:"Exclude",val:true}].map(({label,val})=>(
                      <button key={label} onClick={()=>setExcludeCompanies(val)}
                        style={{padding:"3px 10px",border:"none",cursor:"pointer",
                          background:excludeCompanies===val?(val?"#fee2e2":"#eef2ff"):"#f8fafc",
                          color:excludeCompanies===val?(val?"#dc2626":"#4f46e5"):"#94a3b8",
                          transition:"all .12s"}}>
                        {label}
                      </button>
                    ))}
                  </div>
                  {fCompanies.length>0&&(
                    <span style={{fontSize:11,color:"#94a3b8"}}>
                      {fCompanies.length} selected · {excludeCompanies?"hiding":"showing"} these companies
                    </span>
                  )}
                </div>
                <ChipRow
                  items={companyCounts.map(([c,n])=>({value:c,label:c,count:n}))}
                  selected={fCompanies}
                  onToggle={v=>toggleChip(fCompanies,setFCompanies,v)}
                  color={excludeCompanies?"#dc2626":"#0891b2"}
                  limit={20}/>
              </div>
            )}

            {/* Skills */}
            {skillCounts.length>0&&(
              <div>
                <div className="sec-label">🔧 Skills</div>
                <ChipRow items={skillCounts.map(([s,n])=>({value:s,label:"#"+s,count:n}))}
                  selected={fSkills} onToggle={v=>toggleChip(fSkills,setFSkills,v)} color="#16a34a" limit={20}/>
              </div>
            )}
            {/* Clear */}
            {(fCountry!=="All"||fState!=="All"||fCity||fTypes.length||fModes.length||fSkills.length||fSources.length||fCompanies.length||minRelevance>0)&&(
              <div style={{marginTop:9,borderTop:"1px solid #f1f5f9",paddingTop:7,display:"flex",alignItems:"center",gap:10}}>
                <button onClick={()=>{setFCountry("All");setFState("All");setFCity("");
                  setFTypes([]);setFModes([]);setFSkills([]);setFSources([]);setFCompanies([]);setExcludeCompanies(false);setMinRelevance(0);}}
                  style={{fontSize:12,color:"#ef4444",background:"none",border:"none",cursor:"pointer"}}>
                  <i className="fa-solid fa-xmark" style={{marginRight:4}}/>Clear all filters
                </button>
                <span style={{fontSize:12,color:"#94a3b8"}}>
                  {visibleJobs.length}/{jobs.length} shown
                </span>
              </div>
            )}
          </div>
        )}

        {!streamDone&&jobs.length===0&&(
          <div style={{textAlign:"center",padding:"32px 0",color:"#94a3b8",fontSize:13}}>
            <i className="fa-solid fa-satellite-dish" style={{fontSize:28,marginBottom:8,display:"block",color:"#c7d2fe"}}/>
            Pinging 28 job boards — first results arriving shortly…
          </div>
        )}

        {streamDone&&visibleJobs.length===0&&(
          <div className="card" style={{textAlign:"center",color:"#64748b",padding:24}}>
            <div style={{fontSize:30,marginBottom:8}}>🔍</div>
            No jobs match current filters.<br/>
            <span style={{fontSize:13}}>Clear filters or re-search with different terms.</span>
            <div style={{marginTop:12}}>
              <button className="btn btn-outline" style={{fontSize:12}} onClick={goBack}>← Adjust search</button>
            </div>
          </div>
        )}

        {/* Job cards */}
        {visibleJobs.map(job=>{
          const appliedRec= applications.find(a=>a.jobId===job.id);
          const isApplied = !!appliedRec || applyStatus[job.id]==="done";
          const isViewed  = viewedIds.has(job.id) && !isApplied;
          const canAuto   = supportsAutoApply(job);
          const isChecked = checkedIds.has(job.id);
          const st        = applyStatus[job.id]||"idle";
          const jobCtry   = extractCountry(job.location);
          const rel       = job.relevance??0;

          return (
            <div key={job.id}
              className={`job-card${isChecked?" checked":""}${isApplied?" applied-done":""}`}
              style={{display:"flex",gap:10,
                opacity: isApplied?0.55:isViewed?0.82:1,
                borderColor: isApplied?"#bbf7d0":isViewed?"#ddd6fe":undefined,
                background: isApplied?"#f0fdf4":isViewed?"#faf5ff":undefined,
              }}>
              {/* Checkbox for bulk apply */}
              {canAuto&&(
                <div style={{display:"flex",alignItems:"flex-start",paddingTop:2}}>
                  <input type="checkbox" checked={isChecked} onChange={()=>toggleCheck(job.id)}
                    style={{width:15,height:15,accentColor:"#6366f1",cursor:"pointer",marginTop:1}}/>
                </div>
              )}
              <div style={{flex:1}}>
                <div style={{display:"flex",justifyContent:"space-between",gap:8,flexWrap:"wrap"}}>
                  <div style={{flex:1}}>
                    <div style={{display:"flex",alignItems:"center",gap:5,flexWrap:"wrap"}}>
                      <a href={job.apply_url} target="_blank" rel="noreferrer"
                        onClick={()=>markViewed(job.id)}
                        style={{fontWeight:700,fontSize:14,
                          color: isViewed?"#7c3aed":isApplied?"#15803d":"#0f172a",
                          textDecoration:"none",
                          borderBottom:"1.5px solid transparent",transition:"border-color .12s,color .12s"}}
                        onMouseEnter={e=>{e.currentTarget.style.color="#4f46e5";e.currentTarget.style.borderBottomColor="#4f46e5";}}
                        onMouseLeave={e=>{e.currentTarget.style.color=isViewed?"#7c3aed":isApplied?"#15803d":"#0f172a";e.currentTarget.style.borderBottomColor="transparent";}}
                        title={`Open job at ${job.company}`}>
                        {job.title}
                        <i className="fa-solid fa-arrow-up-right-from-square"
                          style={{fontSize:10,marginLeft:5,opacity:.5,verticalAlign:"middle"}}/>
                      </a>
                      <span style={{background:SOURCE_COLORS[job.source]??"#64748b",color:"#fff",
                        borderRadius:4,padding:"1px 6px",fontSize:11,fontWeight:600}}>{job.source}</span>
                      {(job.remote||isWorldwideRemote(job.location))
                        ?<span style={{background:"#dcfce7",color:"#15803d",borderRadius:4,padding:"1px 6px",fontSize:11,fontWeight:600}}>Remote</span>
                        :<span style={{background:"#f1f5f9",color:"#475569",borderRadius:4,padding:"1px 6px",fontSize:11}}>📍 {jobCtry||job.location}</span>}
                      <span style={{background:"#f1f5f9",color:"#475569",borderRadius:4,padding:"1px 6px",fontSize:11}}>
                        {normalizeJobType(job.employment_type)}
                      </span>
                      {rel>=20&&<span style={{background:"#fef3c7",color:"#92400e",borderRadius:4,padding:"1px 6px",fontSize:11,fontWeight:700}}>
                        ★ {rel>=50?"High":rel>=30?"Good":"Fair"} match ({rel})</span>}
                      {canAuto&&!isApplied&&<span style={{background:"#fef9c3",color:"#b45309",borderRadius:99,padding:"2px 8px",fontSize:11,fontWeight:700}}><i className="fa-solid fa-bolt" style={{marginRight:3}}/>Auto-apply</span>}
                      {isViewed&&<span style={{background:"#ede9fe",color:"#7c3aed",borderRadius:99,padding:"2px 9px",fontSize:11,fontWeight:700,border:"1px solid #ddd6fe"}}><i className="fa-solid fa-eye" style={{marginRight:4}}/>Viewed</span>}
                      {isApplied&&<span style={{background:"#dcfce7",color:"#15803d",borderRadius:99,padding:"2px 9px",fontSize:11,fontWeight:700,border:"1px solid #bbf7d0"}} title={appliedRec?.appNumber}><i className="fa-solid fa-circle-check" style={{marginRight:4}}/>{appliedRec?.appNumber||"Applied"}</span>}
                    </div>
                    <div style={{color:"#64748b",fontSize:12,marginTop:3}}>{job.company} · {job.location||"—"}</div>
                  </div>
                  {job.ats_score!=null&&(
                    <span style={{background:scoreColor(job.ats_score),color:"#fff",
                      borderRadius:99,padding:"2px 8px",fontWeight:700,fontSize:12,whiteSpace:"nowrap"}}>
                      {job.ats_score}% ATS</span>
                  )}
                </div>
                <p style={{fontSize:12,color:"#475569",margin:"5px 0 4px",lineHeight:1.5}}>{job.description_snippet}</p>
                {job.tags.slice(0,8).map(t=>(
                  <button key={t} className="tag"
                    onClick={()=>toggleChip(fSkills,setFSkills,t)}
                    style={{background:fSkills.includes(t)?"#e0f2fe":"#f1f5f9",
                      color:fSkills.includes(t)?"#0369a1":"#475569",
                      fontWeight:fSkills.includes(t)?700:400}}>
                    #{t}</button>
                ))}
                {st!=="idle"&&(
                  <div style={{marginTop:7,padding:"5px 9px",borderRadius:6,fontSize:12,
                    display:"flex",alignItems:"center",gap:5,
                    background:st==="done"?"#dcfce7":st==="failed"?"#fee2e2":"#fef9c3",
                    color:st==="done"?"#15803d":st==="failed"?"#dc2626":"#92400e"}}>
                    {st==="applying"&&<Spinner size={11}/>}
                    {applyMsg[job.id]||"Applying…"}
                  </div>
                )}
                <div style={{marginTop:9,display:"flex",gap:6,flexWrap:"wrap",alignItems:"center"}}>
                  {isApplied?(
                    <span style={{fontSize:12,color:"#15803d",fontWeight:600,display:"flex",alignItems:"center",gap:5,
                      background:"#f0fdf4",border:"1px solid #bbf7d0",borderRadius:8,padding:"5px 11px"}}>
                      <i className="fa-solid fa-circle-check"/>Applied · {appliedRec?.appNumber}
                    </span>
                  ):(
                    <>
                      <button className="btn btn-primary" style={{fontSize:12,padding:"5px 11px"}}
                        disabled={scoringJobId===job.id} onClick={()=>handleOptimize(job)}
                        tabIndex={0} aria-label={`Optimize CV for ${job.title} at ${job.company}`}>
                        {scoringJobId===job.id
                          ?<><Spinner size={11}/>Analyzing…</>
                          :preOptReady.has(job.id)
                            ?<><i className="fa-solid fa-bolt" style={{marginRight:5}}/>Ready to Apply</>
                            :<><i className="fa-solid fa-wand-magic-sparkles" style={{marginRight:5}}/>Optimize & Apply</>
                        }</button>
                      {canAuto&&(st==="idle"?(
                        <button className="btn btn-amber" style={{fontSize:12,padding:"5px 11px"}}
                          onClick={()=>handleQuickApply(job)} tabIndex={0} aria-label={`Quick apply to ${job.title}`}>
                          <i className="fa-solid fa-bolt" style={{marginRight:5}}/>Quick Apply</button>
                      ):st==="applying"?(
                        <button className="btn btn-amber" disabled style={{fontSize:12,padding:"5px 11px"}}>
                          <Spinner size={11}/>Applying…</button>
                      ):(
                        <button className="btn btn-outline" style={{fontSize:12,padding:"5px 11px"}}
                          onClick={()=>setApplyStatus(s=>({...s,[job.id]:"idle"}))}>
                          {st==="done"?"✓ Applied":"↺ Retry"}</button>
                      ))}
                    </>
                  )}
                  <a href={job.apply_url} target="_blank" rel="noreferrer"
                    className="btn btn-outline" style={{fontSize:12,padding:"5px 11px",textDecoration:"none",marginLeft:"auto"}}
                    onClick={()=>markViewed(job.id)}>
                    <i className="fa-solid fa-arrow-up-right-from-square" style={{fontSize:10,marginRight:4}}/>View
                  </a>
                </div>
              </div>
            </div>
          );
        })}

        {streamDone&&jobs.length>0&&(
          <div style={{textAlign:"center",color:"#94a3b8",fontSize:11,padding:"5px 0"}}>
            ✓ {jobs.length} fetched · {visibleJobs.length} shown · {autoApplyVisible.length} auto-apply eligible
          </div>
        )}
        </div>
      </div>
    )}

    {/* ══ STEP 3: OPTIMIZE ══ */}
    {step==="optimize"&&(!optimizeResult||!selectedJob)&&(
      // Redirect to results if session data is missing (e.g. after page refresh)
      <>{(()=>{setStep(resumeId?"results":"upload");return null;})()}</>
    )}
    {step==="optimize"&&optimizeResult&&selectedJob&&(
      <div>
        <div className="card" style={{padding:"11px 16px"}}>
          <div style={{display:"flex",alignItems:"center",gap:7,flexWrap:"wrap"}}>
            <strong>{selectedJob.title}</strong><span>@</span><span>{selectedJob.company}</span>
            <span style={{background:SOURCE_COLORS[selectedJob.source]??"#64748b",color:"#fff",
              borderRadius:4,padding:"1px 6px",fontSize:11,fontWeight:600}}>{selectedJob.source}</span>
          </div>
        </div>
        <div className="card">
          <h2>ATS Score Improvement</h2>
          <div className="diff-row">
            <div className="score-box">
              <div className="score-num" style={{color:scoreColor(optimizeResult.original_ats_score)}}>
                {optimizeResult.original_ats_score}%</div>
              <div className="score-lbl">Original</div>
            </div>
            <div style={{fontSize:22,color:"#94a3b8"}}>→</div>
            <div className="score-box">
              <div className="score-num" style={{color:scoreColor(optimizeResult.optimized_ats_score)}}>
                {optimizeResult.optimized_ats_score}%</div>
              <div className="score-lbl">Optimized</div>
            </div>
            <div style={{flex:1,marginLeft:8}}>
              <div style={{fontWeight:600,fontSize:12,marginBottom:4}}>Keywords added:</div>
              {optimizeResult.keywords_added.slice(0,8).map(kw=>(
                <span key={kw} style={{background:"#dbeafe",color:"#1d4ed8",borderRadius:4,
                  padding:"1px 7px",fontSize:11,marginRight:4,marginBottom:3,display:"inline-block"}}>{kw}</span>
              ))}
            </div>
          </div>
          <h2>Changes Made</h2>
          <ul className="changes-list">{optimizeResult.changes_made.map((c,i)=><li key={i}>{c}</li>)}</ul>
        </div>
        <div className="card">
          <h2>Optimized CV</h2>
          <textarea className="textarea-cv" value={optimizeResult.optimized_text} readOnly/>
          <div style={{marginTop:9,display:"flex",gap:7}}>
            <button className="btn btn-outline" style={{fontSize:12}} onClick={()=>{
              const a=Object.assign(document.createElement("a"),{
                href:URL.createObjectURL(new Blob([optimizeResult.optimized_text],{type:"text/plain"})),
                download:"optimized_cv.txt"});a.click();}}>⬇ Download</button>
            <button className="btn btn-primary" onClick={()=>setStep("apply")}>Proceed to Auto-Apply →</button>
          </div>
        </div>
      </div>
    )}

    {/* ══ STEP 4: APPLY ══ */}
    {step==="apply"&&(!selectedJob||!optimizeResult)&&(
      <>{(()=>{setStep(resumeId?"results":"upload");return null;})()}</>
    )}
    {step==="apply"&&selectedJob&&optimizeResult&&(
      <div>
        <div className="card" style={{padding:"13px 18px",display:"flex",alignItems:"center",
          justifyContent:"space-between",gap:10,flexWrap:"wrap"}}>
          <div>
            <div style={{fontSize:11,color:"#94a3b8",fontWeight:600,textTransform:"uppercase",letterSpacing:".05em",marginBottom:2}}>
              <i className="fa-solid fa-paper-plane" style={{marginRight:5,color:"#6366f1"}}/>Applying to
            </div>
            <strong style={{fontSize:15}}>{selectedJob.title}</strong>
            <span style={{color:"#64748b",fontSize:14}}> @ {selectedJob.company}</span>
          </div>
          <a href={selectedJob.apply_url} target="_blank" rel="noreferrer"
            className="btn btn-outline" style={{fontSize:12,padding:"6px 14px"}}>
            <i className="fa-solid fa-arrow-up-right-from-square" style={{marginRight:5}}/>View Job
          </a>
        </div>
        {applyResult?(
          <div className="card" style={{textAlign:"center",padding:30}}>
            <i className={`fa-solid ${applyResult.success?"fa-circle-check":"fa-triangle-exclamation"}`}
              style={{fontSize:48,color:applyResult.success?"#16a34a":"#f59e0b",marginBottom:12,display:"block"}}/>
            <strong style={{fontSize:16}}>{applyResult.success?"Application Submitted!":"Could not auto-apply"}</strong>
            <p style={{color:"#475569",marginTop:8,fontSize:14,lineHeight:1.6,maxWidth:420,margin:"8px auto 0"}}>
              {applyResult.message}
            </p>
            {applyResult.success&&profile.email&&(
              <p style={{color:"#6366f1",fontSize:12,marginTop:8}}>
                <i className="fa-solid fa-envelope" style={{marginRight:5}}/>
                Confirmation sent to {profile.email}
              </p>
            )}
            {/* Direct Apply — always shown so user can apply manually if auto-apply fails */}
            <div style={{marginTop:18,padding:"14px 16px",background:"#f8fafc",borderRadius:12,
              border:"1px solid #e2e8f0",display:"inline-block",minWidth:320}}>
              <p style={{fontSize:12,color:"#64748b",marginBottom:8,fontWeight:600}}>
                <i className="fa-solid fa-arrow-up-right-from-square" style={{marginRight:5,color:"#6366f1"}}/>
                Apply directly on the company's website:
              </p>
              <a href={selectedJob?.apply_url} target="_blank" rel="noreferrer"
                className="btn btn-primary" style={{fontSize:14,padding:"10px 24px",display:"inline-flex"}}>
                <i className="fa-solid fa-paper-plane" style={{marginRight:7}}/>
                Open Job & Apply Directly
              </a>
            </div>
            <div style={{display:"flex",gap:8,justifyContent:"center",marginTop:14}}>
              <button className="btn btn-outline" style={{fontSize:13}}
                onClick={()=>setStep("applications")}>
                <i className="fa-solid fa-briefcase" style={{marginRight:5}}/>Applications</button>
              <button className="btn btn-outline" style={{fontSize:13}}
                onClick={()=>{if(selectedJob)setJobs(prev=>prev.filter(j=>j.id!==selectedJob.id));setStep("results");setApplyResult(null);}}>
                <i className="fa-solid fa-arrow-left" style={{marginRight:5}}/>Back to Results</button>
            </div>
          </div>
        ):(
          <div className="card">
            <div style={{display:"flex",alignItems:"center",justifyContent:"space-between",marginBottom:12}}>
              <h2 style={{margin:0}}>Your Details</h2>
              {profile.first_name&&profile.email&&(
                <span style={{fontSize:11,color:"#16a34a",fontWeight:600,display:"flex",alignItems:"center",gap:4,
                  background:"#f0fdf4",border:"1px solid #bbf7d0",borderRadius:99,padding:"3px 10px"}}>
                  <i className="fa-solid fa-circle-check"/>Pre-filled from CV
                </span>
              )}
            </div>
            <div style={{display:"flex",gap:8,marginBottom:9}}>
              <div style={{flex:1}}><label className="fl">First name</label>
                <input type="text" value={profile.first_name} onChange={e=>setProfile({...profile,first_name:e.target.value})}/></div>
              <div style={{flex:1}}><label className="fl">Last name</label>
                <input type="text" value={profile.last_name} onChange={e=>setProfile({...profile,last_name:e.target.value})}/></div>
            </div>
            <div style={{display:"flex",gap:8,marginBottom:9}}>
              <div style={{flex:1}}><label className="fl">Email</label>
                <input type="email" value={profile.email} onChange={e=>setProfile({...profile,email:e.target.value})}/></div>
              <div style={{flex:1}}><label className="fl">Phone</label>
                <input type="tel" value={profile.phone} onChange={e=>setProfile({...profile,phone:e.target.value})}/></div>
            </div>
            <div style={{display:"flex",gap:8,marginBottom:11}}>
              <div style={{flex:1}}><label className="fl">Location</label>
                <input type="text" placeholder="City, State" value={profile.location}
                  onChange={e=>setProfile({...profile,location:e.target.value})}/></div>
              <div style={{flex:1}}><label className="fl">Years experience</label>
                <input type="number" min={0} value={profile.years_experience}
                  onChange={e=>setProfile({...profile,years_experience:+e.target.value})}/></div>
            </div>
            <div className="check-row">
              <input type="checkbox" id="auth" checked={profile.authorized_to_work}
                onChange={e=>setProfile({...profile,authorized_to_work:e.target.checked})}/>
              <label htmlFor="auth" style={{margin:0}}>Authorized to work without sponsorship</label>
            </div>
            <div className="check-row" style={{marginBottom:11}}>
              <input type="checkbox" id="confirm" checked={profile.confirm_before_submit}
                onChange={e=>setProfile({...profile,confirm_before_submit:e.target.checked})}/>
              <label htmlFor="confirm" style={{margin:0}}>Open browser for review before submitting (recommended)</label>
            </div>
            <div className="info-box">LinkedIn credentials from <code>LINKEDIN_EMAIL</code>/<code>LINKEDIN_PASSWORD</code> in <code>.env</code>.</div>
            <button className="btn btn-green" style={{width:"100%",padding:11,fontSize:14}}
              disabled={applying||!profile.first_name||!profile.email} onClick={handleApply}>
              {applying?<><Spinner/>Launching browser…</>:"🚀 Auto-Apply Now"}</button>
          </div>
        )}
      </div>
    )}

    {/* ══ APPLICATIONS TAB ══ */}
    {step==="applications"&&(
      <div>
        {/* Back / Home nav */}
        <div style={{display:"flex",alignItems:"center",gap:8,marginBottom:10}}>
          {resumeId&&(
            <button onClick={()=>setStep("results")} tabIndex={0} title="Esc"
              style={{display:"flex",alignItems:"center",gap:6,padding:"6px 13px",
                border:"1.5px solid #e2e8f0",borderRadius:9,background:"#fff",
                cursor:"pointer",fontSize:13,color:"#475569",fontWeight:600,
                transition:"all .13s"}}
              onMouseEnter={e=>{e.currentTarget.style.borderColor="#6366f1";e.currentTarget.style.color="#4f46e5";}}
              onMouseLeave={e=>{e.currentTarget.style.borderColor="#e2e8f0";e.currentTarget.style.color="#475569";}}>
              <i className="fa-solid fa-arrow-left"/>Back to Results
            </button>
          )}
          <button onClick={resetAll} tabIndex={0} title="Alt+H"
            style={{display:"flex",alignItems:"center",gap:6,padding:"6px 13px",
              border:"1.5px solid #6366f1",borderRadius:9,background:"#fff",
              cursor:"pointer",fontSize:13,color:"#4f46e5",fontWeight:600,
              transition:"all .13s"}}
            onMouseEnter={e=>{e.currentTarget.style.background="#eef2ff";}}
            onMouseLeave={e=>{e.currentTarget.style.background="#fff";}}>
            <i className="fa-solid fa-house"/>Home
          </button>
        </div>

        <div className="card" style={{padding:"11px 16px",marginBottom:8}}>
          <div style={{display:"flex",justifyContent:"space-between",alignItems:"center",flexWrap:"wrap",gap:8}}>
            <strong style={{display:"flex",alignItems:"center",gap:7}}>
              <i className="fa-solid fa-briefcase" style={{color:"#6366f1"}}/>
              Applications <span style={{color:"#94a3b8",fontWeight:400}}>({applications.length})</span>
            </strong>
            <div style={{display:"flex",gap:6,alignItems:"center",flexWrap:"wrap"}}>
              <input type="text" placeholder="Search company or title…" value={appSearch}
                onChange={e=>setAppSearch(e.target.value)}
                style={{width:200,padding:"5px 9px",fontSize:13,borderRadius:7}}/>
              <select value={appFilter} onChange={e=>setAppFilter(e.target.value)}
                style={{border:"1.5px solid #e2e8f0",borderRadius:7,padding:"4px 9px",
                  fontSize:13,background:"#f8fafc",cursor:"pointer",outline:"none"}}>
                <option value="All">All statuses</option>
                <option value="applied">Applied</option>
                <option value="reviewing">Reviewing</option>
                <option value="interview">Interview</option>
                <option value="offer">Offer</option>
                <option value="rejected">Rejected</option>
              </select>
              {applications.length>0&&(
                <button className="btn btn-outline" style={{fontSize:12,padding:"4px 10px",color:"#ef4444",borderColor:"#ef4444"}}
                  onClick={()=>{if(confirm("Clear all applications?"))
                    {setApplications([]);saveApplications([], profile.email||undefined);}
                  }}>Clear all</button>
              )}
            </div>
          </div>
        </div>

        {/* Stats row */}
        {applications.length>0&&(
          <div style={{display:"flex",gap:8,marginBottom:10,flexWrap:"wrap"}}>
            {(["applied","reviewing","interview","offer","rejected"] as const).map(s=>{
              const count=applications.filter(a=>a.status===s).length;
              return count>0?(
                <div key={s} style={{background:"#fff",borderRadius:8,padding:"8px 14px",
                  boxShadow:"0 1px 3px rgba(0,0,0,.07)",textAlign:"center",minWidth:80}}>
                  <div style={{fontWeight:700,fontSize:18}}>{count}</div>
                  <div style={{fontSize:11,color:"#64748b",textTransform:"capitalize"}}>{s}</div>
                </div>
              ):null;
            })}
          </div>
        )}

        {applications.length===0?(
          <div className="card" style={{textAlign:"center",color:"#64748b",padding:32}}>
            <i className="fa-solid fa-inbox" style={{fontSize:40,color:"#c7d2fe",marginBottom:12,display:"block"}}/>
            <strong style={{fontSize:15,color:"#475569"}}>No applications yet</strong><br/>
            <span style={{fontSize:13}}>Apply to jobs from the Results page — they'll appear here.</span>
            <div style={{marginTop:12}}>
              <button className="btn btn-primary" style={{fontSize:12}}
                onClick={()=>setStep(resumeId?"results":"upload")}>
                {resumeId?"← Back to results":"Start job search"}</button>
            </div>
          </div>
        ):(
          applications
            .filter(a=>{
              if(appFilter!=="All"&&a.status!==appFilter) return false;
              if(appSearch){
                const s=appSearch.toLowerCase();
                return a.title.toLowerCase().includes(s)||a.company.toLowerCase().includes(s);
              }
              return true;
            })
            .map(app=>(
              <div key={app.id} className="card" style={{padding:"13px 15px"}}>
                <div style={{display:"flex",justifyContent:"space-between",alignItems:"flex-start",gap:8,flexWrap:"wrap"}}>
                  <div style={{flex:1}}>
                    <div style={{display:"flex",alignItems:"center",gap:6,flexWrap:"wrap",marginBottom:3}}>
                      <strong style={{fontSize:14}}>{app.title}</strong>
                      <span style={{background:SOURCE_COLORS[app.source]??"#64748b",color:"#fff",
                        borderRadius:99,padding:"2px 8px",fontSize:11,fontWeight:600}}>{app.source}</span>
                    </div>
                    <div style={{color:"#475569",fontSize:13,fontWeight:500,marginBottom:2}}>
                      <i className="fa-solid fa-building" style={{marginRight:5,color:"#94a3b8"}}/>
                      {app.company}
                      {app.location&&<span style={{color:"#94a3b8",fontWeight:400}}> · {app.location}</span>}
                    </div>
                    {app.appNumber&&(
                      <button onClick={()=>setDetailApp(app)}
                        title="View application details"
                        style={{display:"inline-flex",alignItems:"center",gap:6,marginBottom:3,
                          background:"linear-gradient(135deg,#eef2ff,#f5f3ff)",border:"1px solid #c7d2fe",
                          borderRadius:8,padding:"4px 10px",cursor:"pointer",transition:"all .15s"}}
                        onMouseEnter={e=>{e.currentTarget.style.background="linear-gradient(135deg,#6366f1,#818cf8)";e.currentTarget.style.borderColor="#6366f1";}}
                        onMouseLeave={e=>{e.currentTarget.style.background="linear-gradient(135deg,#eef2ff,#f5f3ff)";e.currentTarget.style.borderColor="#c7d2fe";}}>
                        <i className="fa-solid fa-hashtag" style={{fontSize:10,color:"#6366f1"}}/>
                        <span style={{fontSize:12,fontWeight:800,color:"#4f46e5",letterSpacing:"0.06em"}}>{app.appNumber}</span>
                        <i className="fa-solid fa-eye" style={{fontSize:9,color:"#a5b4fc"}}/>
                      </button>
                    )}
                    <div style={{color:"#94a3b8",fontSize:11,marginTop:2}}>
                      <i className="fa-regular fa-calendar" style={{marginRight:4}}/>
                      Applied {new Date(app.appliedAt).toLocaleDateString("en-US",{month:"short",day:"numeric",year:"numeric"})}
                    </div>
                  </div>
                  <div style={{display:"flex",flexDirection:"column",alignItems:"flex-end",gap:6}}>
                    <select value={app.status}
                      onChange={e=>{
                        const updated=applications.map(a=>a.id===app.id?{...a,status:e.target.value as ApplicationRecord["status"]}:a);
                        setApplications(updated);saveApplications(updated, profile.email||undefined);
                      }}
                      style={{border:"1.5px solid #e2e8f0",borderRadius:6,padding:"4px 8px",
                        fontSize:12,background:"#f8fafc",cursor:"pointer",outline:"none"}}>
                      <option value="applied">Applied</option>
                      <option value="reviewing">Reviewing</option>
                      <option value="interview">Interview</option>
                      <option value="offer">Offer 🎉</option>
                      <option value="rejected">Rejected</option>
                    </select>
                    <div style={{display:"flex",gap:5}}>
                      <a href={app.apply_url} target="_blank" rel="noreferrer"
                        className="btn btn-outline" style={{fontSize:11,padding:"3px 8px",textDecoration:"none"}}>
                        View ↗</a>
                      <button className="btn btn-outline"
                        style={{fontSize:11,padding:"3px 8px",color:"#ef4444",borderColor:"#fca5a5"}}
                        onClick={()=>{
                          const updated=applications.filter(a=>a.id!==app.id);
                          setApplications(updated);saveApplications(updated, profile.email||undefined);
                        }}>✕</button>
                    </div>
                  </div>
                </div>
                {/* Notes */}
                <input type="text" placeholder="Add notes…" value={app.notes}
                  onChange={e=>{
                    const updated=applications.map(a=>a.id===app.id?{...a,notes:e.target.value}:a);
                    setApplications(updated);saveApplications(updated, profile.email||undefined);
                  }}
                  style={{marginTop:8,width:"100%",padding:"5px 9px",fontSize:12,
                    border:"1.5px solid #f1f5f9",borderRadius:6,background:"#f8fafc"}}/>
              </div>
            ))
        )}
      </div>
    )}
  </div>
  </>);
}
