import { useState } from "react";
import { RefreshCcw, ExternalLink } from "lucide-react";

const BASE_MAP_URL = "https://lebanon-weekly-incidents.surge.sh/";

function LiveMap() {
    const [mapUrl, setMapUrl] = useState(BASE_MAP_URL);
    const [loading, setLoading] = useState(true);

    const refreshMap = () => {
        setLoading(true);
        setMapUrl(`${BASE_MAP_URL}?v=${Date.now()}`);
    };

    return (
        <div className="w-full h-[calc(100vh-48px)] rounded-2xl overflow-hidden border border-slate-800 shadow-2xl bg-slate-950 relative">

            <div className="absolute top-3 right-3 z-50 flex gap-2">
                <button
                    onClick={refreshMap}
                    className="flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-900/90 border border-slate-700 text-slate-200 text-sm hover:bg-slate-800"
                >
                    <RefreshCcw size={15} />
                    Reload Map
                </button>

                <a
                    href={mapUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-2 px-3 py-2 rounded-lg bg-blue-600/90 text-white text-sm hover:bg-blue-500"
                >
                    <ExternalLink size={15} />
                    Open
                </a>
            </div>

            {loading && (
                <div className="absolute inset-0 z-40 flex items-center justify-center bg-slate-950 text-slate-300 text-sm">
                    Loading live map...
                </div>
            )}

            <iframe
                src={mapUrl}
                title="Lebanon Incident Map"
                className="w-full h-full border-0 bg-white"
                loading="eager"
                onLoad={() => setLoading(false)}
            />

        </div>
    );
}

export default LiveMap;