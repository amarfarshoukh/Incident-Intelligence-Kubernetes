import {
    FaMapMarkedAlt,
    FaChartBar,
    FaRobot,
    FaDatabase,
    FaTools
} from "react-icons/fa";
import { FaSearch, FaClock, FaBook, FaCheckCircle } from "react-icons/fa";
import { Link } from "react-router-dom";

function Sidebar() {

    return (

        <aside className="
w-72
min-h-screen
bg-[#111827]
border-r
border-[#374151]
p-6
flex
flex-col
">

            <h1 className="text-white text-3xl font-bold mb-10">
                <div className="mb-10">

                    <h1
                        className="
                        text-white
                        text-3xl
                        font-bold
                        "
                    >
                      Operational Intelligence Platform
                    </h1>

                    <p
                        className="
                        text-slate-400
                        text-sm
                        mt-2
                        "
                    > National Center For Remote Sensing , CNRS-L
                        
                    </p>

                </div>
            </h1>

            <nav className="flex flex-col gap-6 text-lg">

                <Link
                    to="/"
                    className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition"
                >
                    <FaChartBar />
                    Dashboard
                </Link>

                <Link
                    to="/map"
                    className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition"
                >
                    <FaMapMarkedAlt />
                    Live Map
                </Link>

                <Link to="/intelligence" className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition">
                    <FaSearch />
                    Intelligence Explorer
                </Link>

                <Link to="/timeline" className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition">
                    <FaClock />
                    Incident Timeline
                </Link>

                <Link to="/knowledge" className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition">
                    <FaBook />
                    Knowledge Base
                </Link>

                <Link to="/quality" className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition">
                    <FaCheckCircle />
                    Data Quality Center
                </Link>
                <Link
                    to="/analytics"
                    className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition"
                >
                    <FaChartBar />
                    Analytics
                </Link>

                <Link
                    to="/pipeline"
                    className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition"
                >
                    <FaDatabase />
                    Operational Control Center
                </Link>

                <Link
                    to="/ml"
                    className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition"
                >
                    <FaRobot />
                    ML Intelligence
                </Link>

                <Link
                    to="/admin"
                    className="flex items-center gap-3 text-slate-300 hover:text-blue-400 transition"
                >
                    <FaTools />
                    Admin Panel
                </Link>

            </nav>

        </aside>

    );

}

export default Sidebar;