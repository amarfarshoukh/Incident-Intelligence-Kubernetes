function DataQuality() {
    const checks = [
        "Duplicate incident detection",
        "Multi-location expansion",
        "Generic Lebanon-only filtering",
        "Wrong coordinate validation",
        "False positive review",
        "Threat level consistency",
        "Arabic text cleaning",
        "GeoJSON location matching"
    ];

    return (
        <div>
            <h1 className="text-white text-4xl font-bold mb-8">
                Data Quality Center
            </h1>

            <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
                <div className="bg-slate-950 border border-slate-800 rounded-2xl p-6">
                    <p className="text-slate-400">Corrections</p>
                    <p className="text-4xl font-bold text-cyan-400">128</p>
                </div>

                <div className="bg-slate-950 border border-slate-800 rounded-2xl p-6">
                    <p className="text-slate-400">False Positives</p>
                    <p className="text-4xl font-bold text-red-400">42</p>
                </div>

                <div className="bg-slate-950 border border-slate-800 rounded-2xl p-6">
                    <p className="text-slate-400">Unknown Locations</p>
                    <p className="text-4xl font-bold text-yellow-400">19</p>
                </div>

                <div className="bg-slate-950 border border-slate-800 rounded-2xl p-6">
                    <p className="text-slate-400">Validation Rules</p>
                    <p className="text-4xl font-bold text-green-400">Active</p>
                </div>
            </div>

            <div className="bg-slate-950 border border-slate-800 rounded-2xl p-6 shadow-xl">
                <h2 className="text-cyan-400 text-2xl font-bold mb-6">
                    Active Quality Controls
                </h2>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {checks.map((check, index) => (
                        <div key={index} className="bg-slate-900 rounded-xl p-4 text-green-400">
                            ✓ {check}
                        </div>
                    ))}
                </div>
            </div>
        </div>
    );
}

export default DataQuality;