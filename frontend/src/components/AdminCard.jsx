function AdminCard({
    title,
    children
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
            text-white
            text-2xl
            font-semibold
            mb-6
            ">
                {title}
            </h2>

            {children}

        </div>

    );

}

export default AdminCard;