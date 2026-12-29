# Machine and method index

**Lab Connect ships two simulator-tested reference profiles. No commercial analyzer has a published Lab Connect bench sign-off.** Use the first table to decide what you can configure today. The hospital machine list and the [Jharkhand manual register](machine-manuals.md) identify candidates and document what is known about their interfaces.

## Supported interfaces and assays

Each column describes one instrument operation. **Simulated** means the release implements that operation and has software evidence. **Bench-verified** requires recorded evidence for the exact model, firmware, host mode and direction. **No** means the profile does not offer the operation. Cancel and update refer to changing an order after it reaches the instrument. A source correction opens a case for review.

<!-- BEGIN PROFILE INDEX -->

| Model and firmware | Connection | Results | Barcode query | Order push | Cancel | Update | Corrections |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [Athenese-Dx ALTA ADX-AUTOCHEM-200](../profiles/adx-autochem-200-v1.json)<br><code>unknown</code> | MLLP/TCP | Bench-verified | No | No | No | No | No |
| [Athenese-Dx ADX-HEME-340](../profiles/adx-heme-340-v1.json)<br><code>V1.3.1.45 T2</code> | MLLP/TCP | Bench-verified | Draft | No | No | No | No |
| [OHC Reference CBC](../profiles/cbc-hl7-v1.json)<br><code>sim-1.0</code> | MLLP/TCP | Simulated | Simulated | Simulated | No | No | Simulated |
| [OHC Reference Chemistry](../profiles/chem-astm-v1.json)<br><code>sim-1.0</code> | ASTM serial | Simulated | No | No | No | No | Simulated |
| [Transasia Erba Mannheim H560](../profiles/erba-h560-v1.json)<br><code>unknown</code> | MLLP/TCP | Draft | Draft | No | No | No | No |

| Profile | Instrument assay | Specimen | Unit (UCUM) | Reference LOINC |
| --- | --- | --- | --- | --- |
| <code>adx-autochem-200-v1</code> | <code>ALB</code> | <code>SER</code> | <code>g/dL</code> | <code>1751-7</code> |
| <code>adx-autochem-200-v1</code> | <code>ALP</code> | <code>SER</code> | <code>U/L</code> | <code>6768-6</code> |
| <code>adx-autochem-200-v1</code> | <code>ALT</code> | <code>SER</code> | <code>U/L</code> | <code>1742-6</code> |
| <code>adx-autochem-200-v1</code> | <code>AMY</code> | <code>SER</code> | <code>U/L</code> | <code>1798-8</code> |
| <code>adx-autochem-200-v1</code> | <code>AST</code> | <code>SER</code> | <code>U/L</code> | <code>1920-8</code> |
| <code>adx-autochem-200-v1</code> | <code>BIL_D</code> | <code>SER</code> | <code>mg/dL</code> | <code>1968-7</code> |
| <code>adx-autochem-200-v1</code> | <code>BIL_T</code> | <code>SER</code> | <code>mg/dL</code> | <code>1975-2</code> |
| <code>adx-autochem-200-v1</code> | <code>CA</code> | <code>SER</code> | <code>mg/dL</code> | <code>17861-6</code> |
| <code>adx-autochem-200-v1</code> | <code>CHOL</code> | <code>SER</code> | <code>mg/dL</code> | <code>2093-3</code> |
| <code>adx-autochem-200-v1</code> | <code>CREA</code> | <code>SER</code> | <code>mg/dL</code> | <code>2160-0</code> |
| <code>adx-autochem-200-v1</code> | <code>CRP</code> | <code>SER</code> | <code>mg/L</code> | <code>1988-5</code> |
| <code>adx-autochem-200-v1</code> | <code>GLU</code> | <code>SER</code> | <code>mg/dL</code> | <code>2345-7</code> |
| <code>adx-autochem-200-v1</code> | <code>HBA1C</code> | <code>LP15247-7</code> | <code>%</code> | <code>4548-4</code> |
| <code>adx-autochem-200-v1</code> | <code>HDL</code> | <code>SER</code> | <code>mg/dL</code> | <code>2085-9</code> |
| <code>adx-autochem-200-v1</code> | <code>LDL</code> | <code>SER</code> | <code>mg/dL</code> | — |
| <code>adx-autochem-200-v1</code> | <code>LIP</code> | <code>SER</code> | <code>U/L</code> | <code>3040-3</code> |
| <code>adx-autochem-200-v1</code> | <code>NA</code> | <code>SER</code> | <code>mmol/L</code> | <code>2951-2</code> |
| <code>adx-autochem-200-v1</code> | <code>PHOS</code> | <code>SER</code> | <code>mg/dL</code> | <code>2777-1</code> |
| <code>adx-autochem-200-v1</code> | <code>K</code> | <code>SER</code> | <code>mmol/L</code> | <code>2823-3</code> |
| <code>adx-autochem-200-v1</code> | <code>RF</code> | <code>SER</code> | <code>IU/mL</code> | <code>11572-5</code> |
| <code>adx-autochem-200-v1</code> | <code>TRIG</code> | <code>SER</code> | <code>mg/dL</code> | <code>2571-8</code> |
| <code>adx-autochem-200-v1</code> | <code>TP</code> | <code>SER</code> | <code>g/dL</code> | <code>2885-2</code> |
| <code>adx-autochem-200-v1</code> | <code>UA</code> | <code>SER</code> | <code>mg/dL</code> | <code>3084-1</code> |
| <code>adx-autochem-200-v1</code> | <code>UREA</code> | <code>SER</code> | <code>mg/dL</code> | <code>3091-6</code> |
| <code>adx-autochem-200-v1</code> | <code>ASO</code> | <code>SER</code> | <code>IU/mL</code> | — |
| <code>adx-autochem-200-v1</code> | <code>CREA_2R</code> | <code>SER</code> | <code>mg/dL</code> | — |
| <code>adx-autochem-200-v1</code> | <code>GGT</code> | <code>SER</code> | <code>U/L</code> | <code>2324-2</code> |
| <code>adx-heme-340-v1</code> | <code>WBC</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>6690-2</code> |
| <code>adx-heme-340-v1</code> | <code>LYM</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>731-0</code> |
| <code>adx-heme-340-v1</code> | <code>MID</code> | <code>LP15247-7</code> | <code>10*9/L</code> | — |
| <code>adx-heme-340-v1</code> | <code>GRAN</code> | <code>LP15247-7</code> | <code>10*9/L</code> | — |
| <code>adx-heme-340-v1</code> | <code>LYM_PER</code> | <code>LP15247-7</code> | <code>%</code> | <code>736-9</code> |
| <code>adx-heme-340-v1</code> | <code>MID_PER</code> | <code>LP15247-7</code> | <code>%</code> | — |
| <code>adx-heme-340-v1</code> | <code>GRAN_PER</code> | <code>LP15247-7</code> | <code>%</code> | — |
| <code>adx-heme-340-v1</code> | <code>RBC</code> | <code>LP15247-7</code> | <code>10*12/L</code> | <code>789-8</code> |
| <code>adx-heme-340-v1</code> | <code>HGB</code> | <code>LP15247-7</code> | <code>g/dL</code> | <code>718-7</code> |
| <code>adx-heme-340-v1</code> | <code>HCT</code> | <code>LP15247-7</code> | <code>%</code> | <code>4544-3</code> |
| <code>adx-heme-340-v1</code> | <code>MCV</code> | <code>LP15247-7</code> | <code>fL</code> | <code>787-2</code> |
| <code>adx-heme-340-v1</code> | <code>MCH</code> | <code>LP15247-7</code> | <code>pg</code> | <code>785-6</code> |
| <code>adx-heme-340-v1</code> | <code>MCHC</code> | <code>LP15247-7</code> | <code>g/dL</code> | <code>786-4</code> |
| <code>adx-heme-340-v1</code> | <code>RDW_CV</code> | <code>LP15247-7</code> | <code>%</code> | <code>788-0</code> |
| <code>adx-heme-340-v1</code> | <code>RDW_SD</code> | <code>LP15247-7</code> | <code>fL</code> | <code>21000-5</code> |
| <code>adx-heme-340-v1</code> | <code>PLT</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>777-3</code> |
| <code>adx-heme-340-v1</code> | <code>MPV</code> | <code>LP15247-7</code> | <code>fL</code> | <code>32623-1</code> |
| <code>adx-heme-340-v1</code> | <code>PDW_CV</code> | <code>LP15247-7</code> | <code>%</code> | — |
| <code>adx-heme-340-v1</code> | <code>PDW_SD</code> | <code>LP15247-7</code> | <code>fL</code> | — |
| <code>adx-heme-340-v1</code> | <code>PCT</code> | <code>LP15247-7</code> | <code>%</code> | — |
| <code>adx-heme-340-v1</code> | <code>PLCC</code> | <code>LP15247-7</code> | <code>10*9/L</code> | — |
| <code>adx-heme-340-v1</code> | <code>PLCR</code> | <code>LP15247-7</code> | <code>%</code> | — |
| <code>cbc-hl7-v1</code> | <code>WBC</code> | <code>EDTA</code> | <code>10*3/uL</code> | <code>6690-2</code> |
| <code>cbc-hl7-v1</code> | <code>HGB</code> | <code>EDTA</code> | <code>g/dL</code> | <code>718-7</code> |
| <code>cbc-hl7-v1</code> | <code>PLT</code> | <code>EDTA</code> | <code>10*3/uL</code> | <code>777-3</code> |
| <code>chem-astm-v1</code> | <code>GLU</code> | <code>SERUM</code> | <code>mg/dL</code> | <code>2345-7</code> |
| <code>chem-astm-v1</code> | <code>CREA</code> | <code>SERUM</code> | <code>mg/dL</code> | <code>2160-0</code> |
| <code>erba-h560-v1</code> | <code>WBC</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>6690-2</code> |
| <code>erba-h560-v1</code> | <code>NEU</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>751-8</code> |
| <code>erba-h560-v1</code> | <code>LYM</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>731-0</code> |
| <code>erba-h560-v1</code> | <code>MON</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>742-7</code> |
| <code>erba-h560-v1</code> | <code>EOS</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>711-2</code> |
| <code>erba-h560-v1</code> | <code>BAS</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>704-7</code> |
| <code>erba-h560-v1</code> | <code>NEU_PER</code> | <code>LP15247-7</code> | <code>%</code> | <code>770-8</code> |
| <code>erba-h560-v1</code> | <code>LYM_PER</code> | <code>LP15247-7</code> | <code>%</code> | <code>736-9</code> |
| <code>erba-h560-v1</code> | <code>MON_PER</code> | <code>LP15247-7</code> | <code>%</code> | <code>5905-5</code> |
| <code>erba-h560-v1</code> | <code>EOS_PER</code> | <code>LP15247-7</code> | <code>%</code> | <code>713-8</code> |
| <code>erba-h560-v1</code> | <code>BAS_PER</code> | <code>LP15247-7</code> | <code>%</code> | <code>706-2</code> |
| <code>erba-h560-v1</code> | <code>RBC</code> | <code>LP15247-7</code> | <code>10*12/L</code> | <code>789-8</code> |
| <code>erba-h560-v1</code> | <code>HGB</code> | <code>LP15247-7</code> | <code>g/dL</code> | <code>718-7</code> |
| <code>erba-h560-v1</code> | <code>HCT</code> | <code>LP15247-7</code> | <code>%</code> | <code>4544-3</code> |
| <code>erba-h560-v1</code> | <code>MCV</code> | <code>LP15247-7</code> | <code>fL</code> | <code>787-2</code> |
| <code>erba-h560-v1</code> | <code>MCH</code> | <code>LP15247-7</code> | <code>pg</code> | <code>785-6</code> |
| <code>erba-h560-v1</code> | <code>MCHC</code> | <code>LP15247-7</code> | <code>g/dL</code> | <code>786-4</code> |
| <code>erba-h560-v1</code> | <code>RDW_CV</code> | <code>LP15247-7</code> | <code>%</code> | <code>788-0</code> |
| <code>erba-h560-v1</code> | <code>RDW_SD</code> | <code>LP15247-7</code> | <code>fL</code> | <code>21000-5</code> |
| <code>erba-h560-v1</code> | <code>PLT</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>777-3</code> |
| <code>erba-h560-v1</code> | <code>MPV</code> | <code>LP15247-7</code> | <code>fL</code> | <code>32623-1</code> |
| <code>erba-h560-v1</code> | <code>PCT</code> | <code>LP15247-7</code> | <code>%</code> | — |
| <code>erba-h560-v1</code> | <code>PLCR</code> | <code>LP15247-7</code> | <code>%</code> | <code>48386-7</code> |
| <code>erba-h560-v1</code> | <code>PLCC</code> | <code>LP15247-7</code> | <code>10*9/L</code> | <code>34167-7</code> |

<!-- END PROFILE INDEX -->

The CBC profile exchanges HL7 2.5.1 over MLLP/TCP. The analyzer connects to send results or query a tube. Lab Connect connects to the analyzer to push an order. The chemistry profile receives ASTM-style results on a 9600 baud, 8N1 serial line. The listed assays are white blood cell count (WBC), haemoglobin (HGB), platelet count (PLT), glucose (GLU) and creatinine (CREA). The profiles specify no physical measurement technique. At setup, the laboratory approves the CARE observation, specimen, unit and method for each assay. [Wire methods and acknowledgements](profiles.md#reference-wire-contracts) · [Activity and method mapping](configure-once.md) · [Software evidence](verification.md)

## Hospital machines identified for integration

The project reports hospital testing with eGov. The public material identifies four models. The separately supplied Jharkhand manuals add evidence for both ALTA models. Firmware and tested directions for individual hospital installations remain unconfirmed. All four are **candidates** in Lab Connect. The product descriptions identify clinical methods to confirm with the lab when mapping results.

| Manufacturer and model | Clinical method or use | What the published instrument evidence establishes |
| --- | --- | --- |
| Mindray **BC-5150** | Five-part differential CBC. Mindray lists impedance for RBC/PLT and laser scatter with dye for WBC differentiation. | A named configuration test has the gateway connect to the analyzer over persistent HL7/TCP. Confirm firmware, result fields and the order exchange on the installed unit. [Mindray specifications](https://www.mindray.com/content/dam/xpace/en_in/resources/brochures/bc-5150-product-brochure-en_in.pdf) · [Configuration fixture](https://github.com/egovhealthcare/mllp_gateway/blob/e6cd39d930cf1135fabab101858249e8a544e4f4/tests/test_transport_device.py#L70-L83) |
| Sysmex **XP-300** | Three-part differential CBC. Sysmex lists direct-current measurement for WBC/RBC/PLT and a non-cyanide method for HGB. Parameter menus vary by market. | The named fixture uses analyzer-initiated ASTM/TCP and a carriage return before the frame terminator. A simulated exchange acknowledges header, patient and terminator records. Collect a result trace and confirm any required query direction. [Sysmex specifications](https://www.sysmex.com/-/media/project/sysmex/sysmex/documents/brochures/xp-300-brochure.pdf?sc_lang=en-us) · [Connection](https://github.com/egovhealthcare/mllp_gateway/blob/e6cd39d930cf1135fabab101858249e8a544e4f4/tests/test_transport_device.py#L97-L112) · [Frame fixture](https://github.com/egovhealthcare/mllp_gateway/blob/e6cd39d930cf1135fabab101858249e8a544e4f4/tests/test_astm.py#L95-L126) |
| Athenese-Dx ALTA **ADX-AUTOCHEM-200** | Automated clinical chemistry with endpoint, fixed-time and kinetic assays. Pin the reagent-specific analytical method for each CARE observation. | The exact-model user manual documents HL7 result transmission over LAN or RS-232 and selectable uni-/bidirectional modes (PDF p. 65). The eGov query handler identifies the tube accession in QRD-8 of a QRY^Q02 message. Record the actual reply and result exchange and whether the installed unit has the optional barcode reader. [Product specifications](https://5.imimg.com/data5/SELLER/Doc/2026/5/609464643/LS/HV/DT/216948468/alta-adx-autochem-200-fully-auto-chemistry-analyzer.pdf#page=4) · [Query handler](https://github.com/egovhealthcare/mllp_gateway/blob/e6cd39d930cf1135fabab101858249e8a544e4f4/src/mllp_gateway/gateway.py#L111-L122) |
| Athenese-Dx ALTA **ADX-HEME-340** | Three-part CBC with impedance cell counts and photometric HGB. Preserve the analyzer’s granulocyte designation when mapping the differential. | The exact-model manual documents network LIS result transmission, optional ACKs and retransmission after an edit (PDF pp. 64, 102–103). The eGov reader names this model when describing extra bytes before an MLLP frame. The direction, assay codes and supported order exchanges require instrument evidence. [Product sheet](https://5.imimg.com/data5/SELLER/Doc/2026/3/589353701/JB/OL/GC/140467942/hematology-analyser-adx-heme-340.pdf) · [Framing note](https://github.com/egovhealthcare/mllp_gateway/blob/e6cd39d930cf1135fabab101858249e8a544e4f4/src/mllp_gateway/mllp/framing.py#L1-L7) |

## Other models named in the Jharkhand documents

| Instrument label | Evidence available | Lab Connect status |
| --- | --- | --- |
| CELQUANT CQ 5 Plus / BF-6900 identity to resolve | The supplied filename names CQ 5 Plus. The protocol itself names BF-6900 and describes results and a barcode worklist. Obtain the instrument nameplate and firmware or an OEM equivalence statement before associating the protocol with a CelQuant. | Candidate with unresolved model identity |
| E-LAB ES-480, ES-380 and ES-200 | The chemistry HL7 manual explicitly lists these three models. It is a source for their family protocol. Its presence alongside an ALTA manual does not establish a shared dialect or an installed E-LAB machine. | Documented family, no released driver |
| ALTA **ADX-CHEM-220** | The Word LIS manual header identifies the model. Results use a fixed binary frame via a CP210x virtual COM port. The frame carries a numeric assay index. Confirm the firmware, code dictionary and units for the site. | Results interface documented, no released driver |

The [manual register](machine-manuals.md) gives the relevant PDF pages, model attribution and outstanding questions, including the semi-automatic LIS material.

## Add a machine

Start with one row identifying the exact commercial model, its source and the observed interface. Record firmware, enabled host options, assays and each proposed direction as evidence becomes available. Add a runnable versioned profile when its driver and software fixtures are ready. Record physical qualification per direction and link to a shareable summary of the signed bench test. Each facility commissions its own binding. [Model entry template and authoring steps](profiles.md#register-a-model) · [Bench sign-off form](bench-signoff.md)
