"""Realistic sample outputs for the mock provider (dev / test only, D-093).

Written for the platform's tests and demos so screens and workflows show proposal-like text at no AI cost. All
content is fictional and generic (no customer, project, price or person); it is chosen by keywords in the
requirement or question. Mock answers are still identifiable: the model is reported as ``mock/<model>``.
"""

from __future__ import annotations

import re

# (keywords, answer paragraphs). The first paragraph cites the first supplied library passage when there is one.
DRAFTS: list[tuple[tuple[str, ...], list[str]]] = [
    (
        ("redundan", "availability", "fault toleran", "hot standby", "failover"),
        [
            "The proposed control system uses dual-redundant controllers, power supplies and control network "
            "interfaces. The standby controller tracks the active one continuously and takes over without a bump "
            "in the outputs if a fault is detected.",
            "Redundant components can be replaced on-line, and every switchover is recorded as a system alarm with "
            "its cause, so maintenance can be planned without stopping the process.",
        ],
    ),
    (
        ("sil", "iec 61511", "iec 61508", "safety instrumented", "overfill", "esd"),
        [
            "The safety functions are implemented in a separate safety instrumented system certified by an "
            "independent body for use up to SIL 3 according to IEC 61508, and engineered following the IEC 61511 "
            "lifecycle.",
            "The required SIL of each function is confirmed from the customer's SIL assessment; proof-test "
            "intervals and bypass management are documented in the safety requirements specification.",
        ],
    ),
    (
        ("cyber", "iec 62443", "firewall", "security zone", "antivirus", "patch"),
        [
            "The system architecture follows IEC 62443 with separate security zones for the control network, the "
            "supervisory network and the business network, connected through managed firewalls and a DMZ.",
            "User accounts are role-based, unused ports and services are disabled, and security patches and "
            "antivirus updates are tested before they are released for the installed system.",
        ],
    ),
    (
        ("training", "course", "operator", "trainee", "competen"),
        [
            "Training is delivered in three parts: operator training on the HMI and daily operation, engineer "
            "training on configuration and maintenance, and on-the-job training during commissioning.",
            "Each course comes with training material in English and a short assessment, and the course schedule "
            "is agreed with the customer during the detailed design phase.",
        ],
    ),
    (
        ("warranty", "guarantee", "defect", "maintenance contract", "support"),
        [
            "The supplied hardware and software are covered by a warranty of twelve months from site acceptance or "
            "eighteen months from delivery, whichever comes first.",
            "During the warranty period defective parts are repaired or replaced, and remote technical support is "
            "available through the local service centre during normal working hours.",
        ],
    ),
    (
        ("spare", "consumable"),
        [
            "Commissioning spares are included in the delivery. A recommended list of spare parts for two years of "
            "operation is provided with quantities and part numbers, so the customer can keep an adequate stock.",
        ],
    ),
    (
        ("document", "manual", "drawing", "as-built"),
        [
            "The documentation package includes the functional design specification, system architecture, cabinet "
            "and wiring drawings, test procedures, operation and maintenance manuals and as-built documents.",
            "All documents are submitted for review in the agreed format and are kept under revision control until "
            "final handover.",
        ],
    ),
    (
        ("fat", "sat", "factory acceptance", "site acceptance", "test", "commissioning"),
        [
            "Factory acceptance testing is performed with the customer before shipment, using the approved FAT "
            "procedure and a simulation of the field signals.",
            "After installation the system is commissioned on site and the site acceptance test confirms the "
            "complete functionality with the real field equipment.",
        ],
    ),
    (
        ("schedule", "project manag", "progress", "kick-off", "execution", "milestone"),
        [
            "A dedicated project manager is the single point of contact from kick-off to handover. Progress is "
            "reported every two weeks against the agreed schedule, together with risks and open actions.",
            "The project follows a phased plan: design, configuration, factory acceptance test, delivery, "
            "installation support, commissioning and site acceptance test.",
        ],
    ),
    (
        ("hmi", "operator station", "workstation", "monitor", "display", "graphic"),
        [
            "Operator stations use industrial-grade workstations with large flat-screen monitors. Process graphics, "
            "trends and alarm summaries follow a consistent design so operators can find information quickly.",
        ],
    ),
    (
        ("integrat", "interface", "erp", "lims", "modbus", "opc", "sap", "third party", "tank gauging"),
        [
            "Interfaces to third-party systems use open standards such as OPC UA and Modbus TCP. Each interface is "
            "defined in an interface specification listing the data points, update rates and responsibilities.",
            "Interfaces are tested during the factory acceptance test with simulators and confirmed on site with "
            "the connected systems.",
        ],
    ),
    (
        ("truck", "loading", "bay", "gantry", "driver", "rfid"),
        [
            "The terminal automation system manages the complete truck loading cycle: order validation, driver and "
            "truck identification, bay assignment, batch control at the loading arm and printing of the delivery "
            "documents.",
            "Loading is permitted only when all safety interlocks are healthy, such as earthing, overfill "
            "protection and the deadman switch.",
        ],
    ),
    (
        ("tank", "inventory", "stock", "gauging"),
        [
            "Tank inventory is calculated from the tank gauging data according to API standards, giving standard "
            "volumes and masses for every tank and product in real time.",
        ],
    ),
    (
        ("blend", "ratio", "recipe", "giveaway", "component"),
        [
            "The blending solution controls the component flows to the recipe ratios and adjusts the recipe on-line "
            "from the analyser results, so the finished product meets its specification with minimum giveaway.",
            "Recipes, blend orders and blend reports are managed in the blending application and exchanged with the "
            "planning system.",
        ],
    ),
    (
        ("analy", "quality", "nir", "ftir", "octane", "property"),
        [
            "On-line analysers measure the key product properties during the blend. Their results are validated "
            "before they are used for control, and laboratory results can be entered to correct the models.",
        ],
    ),
    (
        ("power", "ups", "earthing", "grounding", "surge"),
        [
            "System cabinets are supplied from redundant UPS feeders. Earthing and surge protection follow the "
            "manufacturer's installation guidelines and the applicable IEC standards.",
        ],
    ),
]

DEFAULT_DRAFT = [
    "Yokogawa complies with this requirement. The detailed implementation is described in the system description "
    "and will be confirmed in the functional design specification during detailed engineering.",
]

CHAPTERS: list[tuple[tuple[str, ...], str]] = [
    (
        ("executive", "summary", "introduction"),
        "Yokogawa is pleased to submit this proposal. It describes the proposed solution, the scope of supply and the "
        "way the project will be executed, based on the requirements of the tender documents.",
    ),
    (
        ("scope", "supply", "hardware", "software", "deliverable"),
        "The scope of supply covers the hardware, software and services listed below. Items not listed are excluded "
        "unless stated otherwise in the tender clarifications.",
    ),
    (
        ("execution", "project", "schedule", "plan"),
        "The project is executed by an experienced team under one project manager, following a proven phased "
        "approach with defined milestones, reviews and acceptance tests.",
    ),
    (("training",), "Training is provided for operators and engineers as described below."),
    (
        ("warranty", "support", "maintenance"),
        "Warranty and support services are provided as described below, with local support from the service centre.",
    ),
    (
        ("solution", "system", "architecture", "overview", "technical"),
        "The proposed system is based on Yokogawa's standard products, configured for the operation described in the "
        "tender. The main functions are summarised below.",
    ),
]

DEFAULT_CHAPTER = "This chapter describes how Yokogawa addresses the related requirements of the tender."


def _match(text: str, table: list[tuple[tuple[str, ...], object]]) -> object | None:
    low = text.lower()
    best, score = None, 0
    for keys, value in table:
        hits = sum(1 for k in keys if k in low)
        if hits > score:
            best, score = value, hits
    return best


def draft_for(text: str) -> list[str]:
    found = _match(text, DRAFTS)  # type: ignore[arg-type]
    return list(found) if isinstance(found, list) else list(DEFAULT_DRAFT)


def chapter_intro(heading: str) -> str:
    found = _match(heading, CHAPTERS)  # type: ignore[arg-type]
    return found if isinstance(found, str) else DEFAULT_CHAPTER


def first_sentence(text: str, limit: int = 220) -> str:
    flat = " ".join(text.split())
    return re.split(r"(?<=[.!?])\s", flat, maxsplit=1)[0][:limit].rstrip(".") + "."


# Phase 12: deterministic master-code tagging (fictional keyword table, first match wins; U1 = held for review).
MASTER_CODE_HINTS: list[tuple[tuple[str, ...], str]] = [
    (("price", "pricing", "commercial offer", "payment"), "A3"),
    (("deviation", "clarification"), "A4"),
    (("cv", "personnel", "key staff"), "A6.3"),
    (("hse", "health", "safety"), "A7"),
    (("order", "nomination", "schedul"), "D1"),
    (("gate", "driver", "vehicle"), "D2"),
    (("truck loading", "loading bay", "bays"), "D3"),
    (("weighbridge", "weighing"), "D4"),
    (("jetty", "marine"), "D5"),
    (("pipeline", "receipt"), "D6"),
    (("tank", "inventory"), "D7"),
    (("meter", "metering"), "D8"),
    (("additive", "blending"), "D9"),
    (("bill of lading", "delivery note"), "D10"),
    (("report", "dashboard"), "D11"),
    (("alarm", "event", "notification"), "D12"),
    (("master data",), "D13"),
    (("user access", "role", "audit trail", "password"), "D14"),
    (("laboratory", "lims"), "D15"),
    (("sap", "erp", "host system"), "E1"),
    (("interface", "integration"), "E5"),
    (("cyber", "security", "antivirus"), "F1"),
    (("backup",), "F2"),
    (("hmi", "screen", "display"), "G1"),
    (("architecture", "topology"), "C1"),
    (("redundan", "availability"), "C2"),
    (("server", "hardware", "workstation"), "C3"),
    (("software", "licence", "license"), "C5"),
    (("project schedule", "milestone"), "H1.3"),
    (("fat", "sat", "inspection", "testing"), "H3"),
    (("documentation", "manual", "drawing"), "H6"),
    (("quality",), "H7"),
    (("packing", "shipping"), "H8"),
    (("training",), "H5"),
    (("spare",), "H9"),
    (("warranty",), "H10"),
    (("maintenance", "support"), "H11"),
]


def master_code_for(text: str) -> str:
    low = text.lower()
    for words, code in MASTER_CODE_HINTS:
        if any(w in low for w in words):
            return code
    return "U1"
