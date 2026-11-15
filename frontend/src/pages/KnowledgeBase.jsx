function KnowledgeBase() {
    return (
        <div>
            <h1 className="text-white text-4xl font-bold mb-8">
                Knowledge Base
            </h1>

            <div className="bg-slate-950 border border-slate-800 rounded-2xl p-6 shadow-xl mb-6">
                <input
                    type="text"
                    placeholder="Search location, keyword, category..."
                    className="w-full bg-slate-900 border border-slate-700 rounded-xl p-4 text-white"
                />
            </div>

            <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
                <div className="bg-slate-950 border border-slate-800 rounded-2xl p-6 shadow-xl">
                    <h2 className="text-cyan-400 text-2xl font-bold mb-4">
                        Multilingual Location Intelligence
                    </h2>

                    <p className="text-slate-300"><b className="text-white">Arabic:</b> قبريخا</p>
                    <p className="text-slate-300"><b className="text-white">English:</b> Qabrikha</p>
                    <p className="text-slate-300"><b className="text-white">French:</b> Qabrikha</p>
                    <p className="text-slate-300"><b className="text-white">Admin Level:</b> place</p>
                    <p className="text-slate-300"><b className="text-white">Coordinates:</b> 33.25, 35.46</p>
                </div>

                <div className="bg-slate-950 border border-slate-800 rounded-2xl p-6 shadow-xl">
                    <h2 className="text-cyan-400 text-2xl font-bold mb-4">
                        Incident Category Knowledge
                    </h2>

                    <p className="text-slate-300"><b className="text-white">Category:</b> military_airstrike</p>
                    <p className="text-slate-300"><b className="text-white">Arabic Keywords:</b> غارة، قصف، استهداف</p>
                    <p className="text-slate-300"><b className="text-white">English Keywords:</b> airstrike, shelling, attack</p>
                    <p className="text-slate-300"><b className="text-white">French Keywords:</b> frappe, bombardement</p>
                </div>
            </div>
        </div>
    );
}

export default KnowledgeBase;