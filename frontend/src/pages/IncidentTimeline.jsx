function IncidentTimeline() {
    const events = [
        "Telegram message collected",
        "Incident detected",
        "Location extracted",
        "Threat level assigned",
        "Stored in PostgreSQL/PostGIS",
        "Displayed on live map",
        "Ready for ML review"
    ];

    return (
        <div>
            <h1 className="text-white text-4xl font-bold mb-8">
                Incident Timeline
            </h1>

            <div className="bg-slate-950 border border-slate-800 rounded-2xl p-6 shadow-xl">
                {events.map((event, index) => (
                    <div key={index} className="flex gap-4 mb-6">
                        <div className="text-cyan-400 font-bold">
                            {String(index + 1).padStart(2, "0")}
                        </div>

                        <div>
                            <h2 className="text-white text-xl font-semibold">
                                {event}
                            </h2>

                            <p className="text-slate-400">
                                Operational step recorded in the incident intelligence workflow.
                            </p>
                        </div>
                    </div>
                ))}
            </div>
        </div>
    );
}

export default IncidentTimeline;