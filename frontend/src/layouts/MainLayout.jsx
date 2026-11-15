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