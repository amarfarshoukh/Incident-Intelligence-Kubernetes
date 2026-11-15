function Pipeline() {

    const modules = [

        {
            title: "Telegram Monitoring",
            status: "Online",
            color: "text-green-400",
            info: "Last message received 2 minutes ago",
            button1: "Open Logs",
            button2: "Refresh"
        },

        {
            title: "AI Review",
            status: "Ready",
            color: "text-cyan-400",
            info: "Daily validation system",
            button1: "Run Review",
            button2: "History"
        },

        {
            title: "Map Export",
            status: "Ready",
            color: "text-cyan-400",
            info: "Generate daily incident map",
            button1: "Generate Map",
            button2: "Latest Export"
        },

        {
            title: "Shapefile Export",
            status: "Ready",
            color: "text-cyan-400",
            info: "Generate GIS package",
            button1: "Generate Shapefile",
            button2: "Download Latest"
        },

        {
            title: "Analytics Backup",
            status: "Ready",
            color: "text-cyan-400",
            info: "Backup analytics database",
            button1: "Run Backup",
            button2: "View Backups"
        },

        {
            title: "Machine Learning",
            status: "Pending",
            color: "text-yellow-400",
            info: "Model training and evaluation",
            button1: "Train Model",
            button2: "View Metrics"
        }

    ];

    return (

        <div>

            <h1
                className="
                text-white
                text-4xl
                font-bold
                mb-8
            "
            >
                Operational Control Center
            </h1>

            <div
                className="
                grid
                grid-cols-1
                xl:grid-cols-2
                gap-6
            "
            >

                {modules.map((module, index) => (

                    <div
                        key={index}
                        className="
                        bg-slate-950
                        border
                        border-slate-800
                        rounded-2xl
                        p-6
                        shadow-xl
                    "
                    >

                        <div className="flex justify-between items-center mb-4">

                            <h2
                                className="
                                text-white
                                text-2xl
                                font-bold
                            "
                            >
                                {module.title}
                            </h2>

                            <span
                                className={`
                                font-semibold
                                ${module.color}
                            `}
                            >
                                ● {module.status}
                            </span>

                        </div>

                        <p
                            className="
                            text-slate-400
                            mb-6
                        "
                        >
                            {module.info}
                        </p>

                        <div className="flex gap-3">

                            <button
                                className="
                                bg-cyan-500
                                hover:bg-cyan-400
                                text-black
                                font-bold
                                px-4
                                py-2
                                rounded-xl
                                transition
                            "
                            >
                                {module.button1}
                            </button>

                            <button
                                className="
                                bg-slate-800
                                hover:bg-slate-700
                                text-white
                                px-4
                                py-2
                                rounded-xl
                                transition
                            "
                            >
                                {module.button2}
                            </button>

                        </div>

                    </div>

                ))}

            </div>

        </div>

    );

}

export default Pipeline;