# ER Request Tracker - Project Context

## Purpose

ER Request Tracker is a web application for managing equipment requests, allocation, approval, readiness verification, and logistics preparation for Wireline and related services.

The system is intended to replace fragmented communication through email, Excel files, and manual coordination.

The application must provide transparency for all participants and reduce risks associated with incorrect equipment allocation, missing equipment, outdated certifications, and incorrect equipment locations in RITE.

---

# Main Business Process

## Step 1 - Engineer Creates ER Request

PSD Engineer creates a new ER Request.

Mandatory information:

* ER Number
* Client
* Well Name
* Location
* Mobilization Date
* Estimated Job Duration
* Comments

Status:

```text
Draft
```

---

## Step 2 - Engineer Defines Required Equipment

Engineer requests equipment through Combos.

A Combo represents one possible tool string configuration.

Examples:

* Wired Combo
* MDT Combo
* CMR Combo

Each Combo contains:

* Equipment Type
* Required Quantity
* Main String flag
* Backup String flag

Rules:

* Multiple Combos can exist in one ER Request.
* Combos are NOT simultaneous.
* Required quantity for TLM allocation equals the maximum quantity required among all Combos.

---

## Step 3 - RPE BLM Manager Approval

Purpose:

Verify technical correctness of requested equipment.

Status:

```text
Pending RPE Approval
Approved by RPE
Rejected by RPE
```

---

## Step 4 - TLM Equipment Assignment

TLM Supervisor assigns serial numbers.

Equipment source:

RITE Export

Assignment is performed by:

Equipment Type + Serial Number

Never by Serial Number alone.

Reason:

Duplicate serial numbers may exist for different equipment types.

Example:

AH-341 SN ENP009
SPCCL-AA SN ENP009

These must be treated as different assets.

---

# Equipment Availability Rules

## Available

Conditions:

* Availability = HOME
* Technical Status = O

Status:

```text
READY
```

---

## Warning

Conditions:

* Equipment is HOME
* Technical Status is not O

Examples:

* Service Due
* Repair Required
* Certification Issue

Status:

```text
WARNING
```

Assignment allowed.

---

## Blocked

Conditions:

* Equipment belongs to another active ER
* Equipment is allocated
* Equipment is in External PAU

Status:

```text
BLOCKED
```

Assignment prohibited.

Reason must be displayed.

Example:

```text
Allocated to ER-2026-017
Mobilization: 15-Jun-2026
Status: Approved
```

---

# Home PAU Logic

Users can define multiple Home PAUs.

Examples:

* RAH
* RMM
* RSH7

Priority:

1. Home PAU
2. Neighboring PAU
3. External PAU

External PAU equipment remains visible but BLOCKED.

---

# ER Team Process

After TLM assignment, equipment is transferred to ER Team.

Responsibilities:

* Verify assigned serial numbers
* Verify physical availability
* Prepare shipment
* Build baskets / cargo units

Status:

```text
Assigned
Under ER Team Preparation
Prepared
```

---

# Basket Management

ER Team creates baskets.

Each basket contains:

* Basket Number
* Equipment List
* Certification Status

Example:

Basket 1

* AH-341
* ECH-MJA
* EDTG-B

Basket 2

* CMRH-AA
* CMRC-BC

Output:

Shipment Readiness Report

---

# Logistics Output

Final report must contain:

* Number of cargo units
* Basket composition
* Certification status
* Shipment readiness

Automatically distributed to:

* TLM
* ER Team
* Logistics Coordinator
* Request Owner

---

# User Roles

## PSD Engineer

Permissions:

* Create ER Requests
* Edit own ER Requests
* Define Combos
* Submit for approval

---

## RPE BLM Manager

Permissions:

* Approve requests
* Reject requests

---

## TLM Supervisor

Permissions:

* Assign equipment
* Review readiness

---

## ER Team

Permissions:

* Verify equipment
* Build baskets
* Generate shipment report

---

## GU TLM Manager

Permissions:

* Final approval

---

## Admin

Permissions:

* User management
* Remove stale allocations
* Correct equipment registry
* Repair database inconsistencies

---

# Data Sources

## RITE Export

Primary source of equipment information.

Required fields:

* Equipment ID
* Equipment Type
* Serial Number
* Availability
* PAU
* Technical Status
* Life
* Certification
* Repair Status
* Service Status
* Modification Status

---

# Reporting

Required reports:

## Engineer View

Displays:

* Combos
* Main Strings
* Backup Strings

---

## TLM View

Displays:

* Aggregated equipment requirements
* Assigned serial numbers
* Readiness status

---

## Shipment View

Displays:

* Baskets
* Cargo units
* Certification status

---

# Development Rules

1. Business logic is more important than UI.
2. Never change allocation logic without reviewing PROJECT_CONTEXT.md.
3. Never assign equipment using Serial Number only.
4. External PAU equipment must remain visible.
5. BLOCKED and WARNING logic must remain separate.
6. Combos are not simultaneous.
7. TLM requirements are calculated using maximum quantity across Combos.
8. Every significant change must be committed to Git before further development.

---

# Current Project Status

Current baseline commit:

26a3d97

Description:

Initial ER Request Tracker baseline stored in Git and GitHub.
