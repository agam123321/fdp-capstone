# Oracle Fusion Cloud FBDI Upload & Ingestion Guide (Optional Step)

> **IMPORTANT NOTICE:**  
> **Status:** **OPTIONAL / NOT EXECUTED**  
> In accordance with the Capstone Project instructions (Deck slide 13, slide 21, and project plan), the actual upload to a live Oracle Fusion Cloud pod is optional. No live Oracle Cloud instance credentials or ERP endpoints were configured for this run.  
> **Integrity Statement:** No fake screenshots, fabricated Process IDs, or synthetic cloud logs are provided in this documentation. This guide details the standard, production-ready operational procedure for executing FBDI ingestion in Oracle Fusion Cloud.

---

## 1. Prerequisites for Fusion Cloud Ingestion

Before initiating FBDI ingestion into Oracle Fusion Cloud, ensure the following requirements are met:

### Security Roles
The executing user must have the following Oracle Cloud job roles assigned:
- `Integration Specialist` (`ORA_FND_INTEGRATION_SPECIALIST_JOB`)
- `Product Manager` / `Product Information Management Administrator` (`ORA_EGP_PRODUCT_MANAGER_JOB`)
- `Inventory Manager` (`ORA_INV_INVENTORY_MANAGER_JOB`)

### Environment Readiness
- Target Inventory Organizations (e.g., `MST`, `SEA`, `DAL`, `CHI`) must be active in Fusion Enterprise Structures.
- Units of Measure (e.g., `Ea`, `Box`, `Case`, `Kg`, `Lb`, `M`, `Ft`, `L`, `Hr`) must be defined in Fusion UOM Classes.
- Item Classes (e.g., `Electronic Components`, `Mechanical Parts`, `Raw Materials`, `MRO Supplies`) and Catalog Category Sets (`Inventory Category`) must be pre-configured.

---

## 2. Standard Oracle Fusion FBDI Ingestion Procedure

The ingestion workflow consists of two sequential scheduled processes executed via Oracle Enterprise Scheduler (ESS).

```mermaid
sequenceDiagram
    autonumber
    actor Practitioner as Migration Practitioner
    participant UCM as Oracle Universal Content Management (UCM)
    participant ESS as Scheduled Processes (ESS)
    participant INT as Interface Tables (EGP_*_INTERFACE)
    participant BASE as Fusion Base Tables (EGP_SYSTEM_ITEMS_B)
    participant UI as Product Information Management UI

    Practitioner->>ESS: Submit "Load Interface File for Import"<br/>(Attach InventoryItemImport_*.zip, Process: "Item Import")
    ESS->>UCM: Transfer ZIP to UCM repository
    ESS->>INT: Unpack ZIP & run "Load File to Interface" for each CSV
    INT-->>ESS: Confirm interface tables populated
    Practitioner->>ESS: Submit "Item Import" ESS Job<br/>(Batch ID: 1, Transaction: CREATE)
    ESS->>INT: Validate and read interface records
    ESS->>BASE: Commit validated records to Base Tables
    BASE-->>ESS: Complete import & generate execution log
    Practitioner->>UI: Spot-check migrated items & verify attributes
```

---

## 3. Step-by-Step Execution Instructions

### Step 1: Load Interface File for Import (Stage to Interface Tables)
1. Log in to the Oracle Fusion Cloud Applications portal.
2. From the Navigator (hamburger menu), navigate to:  
   **Tools** $\rightarrow$ **Scheduled Processes**.
3. Click **Schedule New Process**.
4. In the dialog:
   - **Type:** `Job`
   - **Name:** `Load Interface File for Import`
   - Click **OK**.
5. In the Process Details window:
   - **Import Process:** Select `Item Import` (or `Import Items`).
   - **Data File:** Select **Upload a new file**, browse and choose the packaged archive [`InventoryItemImport_run-local.zip`](evidence/InventoryItemImport_run-local.zip).
6. Click **Submit**. Note the parent Process ID.

### Step 2: Monitor Interface Loader Sub-Processes
1. The parent job `Load Interface File for Import` unpacks the zip file and dynamically spawns child jobs named `Load File to Interface` for each CSV in the package:
   - `EgpSystemItemsInterface.csv` $\rightarrow$ loads into `EGP_SYSTEM_ITEMS_INTERFACE`.
   - `EgpItemCategoriesInterface.csv` $\rightarrow$ loads into `EGP_ITEM_CATEGORIES_INTERFACE`.
2. Refresh the Scheduled Processes table until all child jobs and the parent job display status **Succeeded**.

---

### Step 3: Execute Item Import Process (Interface to Base Tables)
1. Return to **Scheduled Processes** $\rightarrow$ **Schedule New Process**.
2. Search and select the process:  
   **Name:** `Item Import`
3. Enter the runtime parameters matching the migration contract:
   - **Batch ID:** `1` (or matching the `${BATCH_ID}` used during pipeline transformation).
   - **Batch Description:** `GlobalTech Inventory Migration Wave 1`.
   - **Process Option:** `1 - Create and Update` (or `Create`).
   - **Process Allowed Actions:** `All`.
4. Click **Submit**.

---

### Step 4: Review Import Execution Report & Diagnostic Logs
1. Once the `Item Import` job status changes to **Succeeded** (or **Warning**), select the job in the Scheduled Processes table.
2. In the lower pane under **Output**, click the generated `Item Import Output Report` (PDF / Text).
3. Review the report summary:
   - **Total Records Processed**
   - **Records Successfully Imported**
   - **Records Errored in Interface**
4. If interface errors occur, inspect the interface error table `EGP_INTERFACE_ERRORS` using Oracle Transactional Business Intelligence (OTBI) or BIP data models to review error messages and error column codes.

---

### Step 5: Post-Migration Spot-Check & UI Verification
Perform visual spot-checks of 5 to 10 migrated items across multiple organizations in the Fusion UI:

1. Navigate to:  
   **Product Management** $\rightarrow$ **Product Information Management** $\rightarrow$ **Tasks** $\rightarrow$ **Manage Items**.
2. Query items by Organization and Item Number:
   - Example 1 (Seattle Master Item): Organization: `SEA`, Item Number: `EL-RES-1001`
   - Example 2 (Dallas Mechanical Part): Organization: `DAL`, Item Number: `ME-BLT-2001`
   - Example 3 (Model Item in MST): Organization: `MST`, Item Number: `FG-PUMP-8000`
3. Verify that all key attributes migrated accurately:
   - **Item Overview:** Item Number, Description, Item Class, Status (`Active`/`Pending`).
   - **Primary Attributes:** Primary UOM, User Item Type, Long Description.
   - **Specifications $\rightarrow$ Manufacturing:** Stock Enabled, Inventory Item, MTL Transactions Enabled flags.
   - **Specifications $\rightarrow$ Purchasing:** Purchasing Item flag.
   - **Specifications $\rightarrow$ Sales and Order Management:** Customer Ordered, Shippable flags.
   - **Categories:** Verify assignment to Category Set `Inventory Category` with category matching the item class.
   - **Relationships / Structure:** Verify child items (`FG-PUMP-8000-C1`, `FG-PUMP-8000-C2`) correctly associate with parent model `FG-PUMP-8000`.

---

## 4. Rollback & Remediation Plan

If interface import requires rollback:
1. **Purge Interface Tables:** Run scheduled process `Purge Interface Tables` with parameter `Import Process = Item Import` and `Load Request ID = <Process_ID>` to purge staged interface records.
2. **Delete / Inactivate Items:** If records were committed to base tables in error, utilize the `Item Delete` FBDI or update lifecycle status to `Inactive` using an update batch.
3. **Correct Source / Transformation:** Fix underlying legacy defects in `rejected_rows.csv` at the source or refine SKILL.md transformation rules, rerun the pipeline, and package a new FBDI version.
