import TopNavbar from "../components/TopNavbar";

function MainLayout({ children }) {

    return (

        <div
            className="
            min-h-screen
            bg-[#0f1117]
            "
        >

            <TopNavbar />

            <div className="bg-amber-950/40 border-b border-amber-800/50 px-3 py-1 text-[11px] text-amber-200 text-center">
                SYNTHETIC DEMONSTRATION DATA · Records shown here are invented for this university assignment.
            </div>

            <main
                className="
                px-3
                pt-1
                pb-2
                "
            >
                {children}
            </main>

        </div>

    );

}

export default MainLayout;
