function StatCard({
    title,
    value,
    color
}) {

    return (

        <div className="
        bg-[#1F2937]
        border
        border-[#374151]
        rounded-2xl
        p-6
        shadow-xl
        ">

            <h2 className="
            text-slate-400
            text-lg
            mb-3
            ">
                {title}
            </h2>

            <p className={`
            text-4xl
            font-bold
            ${color}
            `}>
                {value}
            </p>

        </div>

    );

}

export default StatCard;