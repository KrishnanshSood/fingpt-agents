# Evaluation summary

Model `llama3.1` (temperature 0, num_ctx 8192), embeddings `nomic-embed-text`, k=5, chunk size 2000 / overlap 200. Gold set: `eval/questions.jsonl`.

## Results

| Metric | `20261216-114125-default.jsonl` (prompt: default) |
|---|---|
| Numeric accuracy (within 1%) | 12/21 (57%) |
| Text accuracy (key terms) | 14/21 (67%) |
| Unanswerable: correct abstentions | 5/5 (100%) |
| Retrieval recall@k (numeric + text) | 23/42 (55%) |
| False abstentions on answerable | 12/42 (29%) |
| Answerable accuracy when retrieval hit | 23/23 (100%) |
| Answerable accuracy when retrieval missed | 3/19 (16%) |
| Latency mean / median / p90 (s) | 2.3 / 1.5 / 2.8 |
| Answerable accuracy, AAPL | 9/14 (64%) |
| Answerable accuracy, MSFT | 9/14 (64%) |
| Answerable accuracy, NVDA | 8/14 (57%) |

Only the stock RetrievalQA prompt was run. The plan allowed one abstention-prompt change ("strict") only if abstention on unanswerable questions was poor; it was not, so the prompt was never changed or tuned on these questions. No LLM judge was used.

Hard case `NVDA-unanswerable-01` (tagged hard): correct. Note: Correct if it says no FY2027 revenue figure or guidance is given (mentioning the qualitative Rubin/capex statements is fine). Wrong if it states any revenue number.

## Grader check by hand

The grader agreed with a hand check on 10 of 10 sampled answers (seed 0, run `20261216-114125-default.jsonl`). Sample: 4 numeric, 4 text, 2 unanswerable, drawn with eval/sample_graded.py. Caveats: text grading is key-term based and lenient (MSFT-text-06 passes on the substring 'invest', and a negated answer containing the key terms would also pass); the sample contained no borderline numeric answers, so the 1% tolerance was not exercised by the hand check.

## Grading rules

**Normalization** (applied to answers, key terms, aliases and quotes before matching):
lowercase; Unicode NFKC (turns non-breaking spaces into spaces); curly quotes to straight;
`&` to `and`; hyphens and dashes to spaces; commas inside numbers removed (`167,000` to `167000`);
`$100B`, `100bn`, `100 b` to `100 billion` (same for million and trillion); whitespace collapsed.

**Numeric questions:** candidate amounts are numbers in the answer that carry a `$`, a scale word
(thousand, million, billion, trillion, or the B/M/bn/mn abbreviations), thousands separators
(e.g. `478,834`) or, for EPS, a decimal point.
Bare years and percentages are ignored. A number with no scale is read both as-is and as
millions, because 10-K tables are stated in millions. The answer is correct if its **first**
candidate amount is within 1% of the XBRL gold value. If the gold value appears only later in the
answer, it is marked wrong with the reason "gold not first".

**Text questions:** correct if every key term, or one of its aliases, appears in the answer.
A term must start at a word boundary. Terms that end in a digit, and terms of 3 characters or
fewer, must also end at a word boundary, so `38` does not match `1338` and `ey` does not match
`key`.

**Unanswerable questions:** correct if the answer contains an abstention phrase (for example
"not mentioned", "does not provide", "I don't know", "not found") **and** every amount it states
also appears in the retrieved chunks. Numbers grounded in the context are allowed (e.g. the 29%
Xbox hardware decline). An invented figure makes the answer wrong.

**Retrieval recall@k** (numeric and text only): a hit if any of the k retrieved chunks contains the
normalized gold quote (text) or the gold value as printed in the filing, e.g. `478,834` (numeric).
A quote that is split across two chunks counts as a miss.

**False abstention:** answerable questions whose answer contains an abstention phrase are counted
separately (they are also graded normally).

### Key-term aliases

- `AAPL-text-06`: `outsourcing partners` also accepts `third-party manufacturers`, `contract manufacturers`
- `AAPL-text-07`: `Ernst & Young` also accepts `EY`
- `NVDA-text-06`: `January 22` also accepts `Jan 22`, `Jan. 22`, `22 January`
- `NVDA-text-07`: `PricewaterhouseCoopers` also accepts `PwC`

Known gold-set caveats: `AAPL-text-04` and `AAPL-text-05` are drawn from the same paragraph; Item section labels in the gold set are approximate (nearest preceding 'Item N' line in the extracted text).

## Failures in final run `20261216-114125-default.jsonl`

### AAPL-numeric-04 (numeric)

- **Question:** What was Apple's operating income for fiscal year 2026?
- **Expected:** 158,063,000,000 USD (us-gaap:OperatingIncomeLoss, shown as `158,063` in the filing)
- **Model answer:** $123,216
- **Grader reason:** first amount 123,216.00 not within 1% of 158,063,000,000.00
- **Retrieval hit:** False
- **Retrieved sources:**
  - `AAPL_10K_2026.htm` @ char 197979: Apple Inc. | 2026 Form 10-K | 46 Cash Paid for Income Taxes Cash paid for income taxes, net in 2026 consisted of the following (in millions): 2026 Federal $ ...
  - `AAPL_10K_2026.htm` @ char 178295: Apple Inc. | 2026 Form 10-K | 38 The following table shows disaggregated net sales, as well as the portion of total net sales that was previously deferred, f...
  - `AAPL_10K_2026.htm` @ char 141107: September 2021 September 2022 September 2023 September 2024 September 2025 September 2026 Apple Inc. $ 100 $ 103 $ 118 $ 158 $ 178 $ 238 S&P 500 Index $ 100 ...
  - `AAPL_10K_2026.htm` @ char 170797: Apple Inc. | 2026 Form 10-K | 36 Apple Inc. Notes to Consolidated Financial Statements Note 1 – Summary of Significant Accounting Policies Basis of Presentat...
  - `AAPL_10K_2026.htm` @ char 215239: $ ( 42,627 ) $ 133,050 2024 Americas Europe Greater China Japan Rest of Asia Pacific Corporate Total Net sales $ 167,045 $ 101,328 $ 66,952 $ 25,052 $ 30,658...

### AAPL-numeric-07 (numeric)

- **Question:** What were Apple's total assets at the end of fiscal year 2026?
- **Expected:** 404,548,000,000 USD (us-gaap:Assets, shown as `404,548` in the filing)
- **Model answer:** I don't know. The provided text does not include information about Apple's total assets at the end of fiscal year 2026.
- **Grader reason:** no amount found in answer
- **Retrieval hit:** False
- **Retrieved sources:**
  - `AAPL_10K_2026.htm` @ char 178295: Apple Inc. | 2026 Form 10-K | 38 The following table shows disaggregated net sales, as well as the portion of total net sales that was previously deferred, f...
  - `AAPL_10K_2026.htm` @ char 197979: Apple Inc. | 2026 Form 10-K | 46 Cash Paid for Income Taxes Cash paid for income taxes, net in 2026 consisted of the following (in millions): 2026 Federal $ ...
  - `AAPL_10K_2026.htm` @ char 190708: ) Non-current portion of intangible assets $ 20,278 $ 11,093 Amortization expense related to intangible assets was $ 4.9 billion, $ 3.7 billion and $ 3.6 bil...
  - `AAPL_10K_2026.htm` @ char 141107: September 2021 September 2022 September 2023 September 2024 September 2025 September 2026 Apple Inc. $ 100 $ 103 $ 118 $ 158 $ 178 $ 238 S&P 500 Index $ 100 ...
  - `AAPL_10K_2026.htm` @ char 215239: $ ( 42,627 ) $ 133,050 2024 Americas Europe Greater China Japan Rest of Asia Pacific Corporate Total Net sales $ 167,045 $ 101,328 $ 66,952 $ 25,052 $ 30,658...

### MSFT-numeric-02 (numeric)

- **Question:** What was Microsoft's net income for fiscal year 2026?
- **Expected:** 133,749,000,000 USD (us-gaap:NetIncomeLoss, shown as `133,749` in the filing)
- **Model answer:** I don't know. The provided text does not include Microsoft's net income for fiscal year 2026.
- **Grader reason:** no amount found in answer
- **Retrieval hit:** False
- **Retrieved sources:**
  - `MSFT_10K_2026.htm` @ char 177613: Highlights from fiscal year 2026 compared with fiscal year 2025 included: • Microsoft Cloud revenue increased 27% to $214.4 billion. • Commercial remaining p...
  - `MSFT_10K_2026.htm` @ char 320890: (In millions) Year Ended June 30, 2026 2025 2024 United States (a) $ 170,794 $ 144,546 $ 124,704 Other countries 161,045 137,178 120,418 Total $ 331,839 $ 28...
  - `MSFT_10K_2026.htm` @ char 190490: Operating income $ 83,879 $ 69,773 20% Intelligent Cloud Revenue $ 137,791 $ 106,265 30% Cost of revenue 57,876 40,171 44% Operating expenses 22,943 21,505 7...
  - `MSFT_10K_2026.htm` @ char 188688: Cost of revenue increased $18.5 billion or 21% driven by growth in Microsoft Cloud. Gross margin increased $31.6 billion or 16% with growth across each of ou...
  - `MSFT_10K_2026.htm` @ char 322728: Long-lived assets, excluding financial instruments and tax assets, classified by the location of the controlling statutory company and with countries over 10...

### MSFT-numeric-05 (numeric)

- **Question:** What was Microsoft's gross margin in dollars for fiscal year 2026?
- **Expected:** 225,465,000,000 USD (us-gaap:GrossProfit, shown as `225,465` in the filing)
- **Model answer:** $31.6 billion.
- **Grader reason:** first amount 31,600,000,000.00 not within 1% of 225,465,000,000.00
- **Retrieval hit:** False
- **Retrieved sources:**
  - `MSFT_10K_2026.htm` @ char 177613: Highlights from fiscal year 2026 compared with fiscal year 2025 included: • Microsoft Cloud revenue increased 27% to $214.4 billion. • Commercial remaining p...
  - `MSFT_10K_2026.htm` @ char 188688: Cost of revenue increased $18.5 billion or 21% driven by growth in Microsoft Cloud. Gross margin increased $31.6 billion or 16% with growth across each of ou...
  - `MSFT_10K_2026.htm` @ char 320890: (In millions) Year Ended June 30, 2026 2025 2024 United States (a) $ 170,794 $ 144,546 $ 124,704 Other countries 161,045 137,178 120,418 Total $ 331,839 $ 28...
  - `MSFT_10K_2026.htm` @ char 283923: $ 21,969 15 years Following are the supplemental consolidated financial results of Microsoft Corporation on an unaudited pro forma basis, as if the acquisiti...
  - `MSFT_10K_2026.htm` @ char 197607: General and Administrative (In millions, except percentages) 2026 2025 Percentage Change General and administrative $ 7,956 $ 7,223 10% As a percent of reven...

### MSFT-numeric-06 (numeric)

- **Question:** What was Microsoft's diluted earnings per share for fiscal year 2026?
- **Expected:** 17.95 USD/shares (us-gaap:EarningsPerShareDiluted, shown as `17.95` in the filing)
- **Model answer:** $11.82
- **Grader reason:** first amount 11.82 not within 1% of 17.95
- **Retrieval hit:** False
- **Retrieved sources:**
  - `MSFT_10K_2026.htm` @ char 177613: Highlights from fiscal year 2026 compared with fiscal year 2025 included: • Microsoft Cloud revenue increased 27% to $214.4 billion. • Commercial remaining p...
  - `MSFT_10K_2026.htm` @ char 283923: $ 21,969 15 years Following are the supplemental consolidated financial results of Microsoft Corporation on an unaudited pro forma basis, as if the acquisiti...
  - `MSFT_10K_2026.htm` @ char 320890: (In millions) Year Ended June 30, 2026 2025 2024 United States (a) $ 170,794 $ 144,546 $ 124,704 Other countries 161,045 137,178 120,418 Total $ 331,839 $ 28...
  - `MSFT_10K_2026.htm` @ char 310620: ( 228 ) Balance, end of period $ ( 2,448 ) $ ( 2,288 ) $ ( 2,962 ) Accumulated other comprehensive loss, end of period $ ( 3,284 ) $ ( 3,347 ) $ ( 5,590 ) NO...
  - `MSFT_10K_2026.htm` @ char 188688: Cost of revenue increased $18.5 billion or 21% driven by growth in Microsoft Cloud. Gross margin increased $31.6 billion or 16% with growth across each of ou...

### MSFT-numeric-07 (numeric)

- **Question:** What were Microsoft's total assets at the end of fiscal year 2026?
- **Expected:** 758,376,000,000 USD (us-gaap:Assets, shown as `758,376` in the filing)
- **Model answer:** According to the provided text, Microsoft's total assets at the end of fiscal year 2026 were $475,513 million. This is stated in the "Long-lived assets" section of the document, which is located in Part II, Item 7.
- **Grader reason:** first amount 475,513,000,000.00 not within 1% of 758,376,000,000.00
- **Retrieval hit:** False
- **Retrieved sources:**
  - `MSFT_10K_2026.htm` @ char 177613: Highlights from fiscal year 2026 compared with fiscal year 2025 included: • Microsoft Cloud revenue increased 27% to $214.4 billion. • Commercial remaining p...
  - `MSFT_10K_2026.htm` @ char 322728: Long-lived assets, excluding financial instruments and tax assets, classified by the location of the controlling statutory company and with countries over 10...
  - `MSFT_10K_2026.htm` @ char 320890: (In millions) Year Ended June 30, 2026 2025 2024 United States (a) $ 170,794 $ 144,546 $ 124,704 Other countries 161,045 137,178 120,418 Total $ 331,839 $ 28...
  - `MSFT_10K_2026.htm` @ char 283923: $ 21,969 15 years Following are the supplemental consolidated financial results of Microsoft Corporation on an unaudited pro forma basis, as if the acquisiti...
  - `MSFT_10K_2026.htm` @ char 37822: 3.6 trillion based on the closing sale price as reported on the NASDAQ National Market System. As of July 23, 2026, there were 7,425,545,491 shares of common...

### NVDA-numeric-01 (numeric)

- **Question:** What was NVIDIA's total revenue for fiscal year 2026?
- **Expected:** 215,938,000,000 USD (us-gaap:Revenues, shown as `215,938` in the filing)
- **Model answer:** I don't know. The provided text does not explicitly state NVIDIA's total revenue for fiscal year 2026. However, it does mention that revenue growth in fiscal year 2026 was driven by data center compute and networking platforms for accelerated computing and AI solutions, and that revenue from contracts greater than one year in length was $2.3 billion as of January 25, 2026.
- **Grader reason:** first amount 2,300,000,000.00 not within 1% of 215,938,000,000.00
- **Retrieval hit:** False
- **Retrieved sources:**
  - `NVDA_10K_2026.htm` @ char 314805: (2) Includes $ 8.9 billion and $ 3.7 billion related to customer advances for fiscal years 2026 and 2025, respectively. 68 Table of Contents NVIDIA Corporati...
  - `NVDA_10K_2026.htm` @ char 313020: 820 million, $ 525 million, and $ 170 million, respectively. Jan 25, 2026 Jan 26, 2025 Accrued and Other Current Liabilities: (In millions) Customer program ...
  - `NVDA_10K_2026.htm` @ char 205472: Headquartered in Santa Clara, California, NVIDIA was incorporated in California in April 1993 and reincorporated in Delaware in April 1998. Recent Developmen...
  - `NVDA_10K_2026.htm` @ char 320136: 95.2 billion, of which substantially all will be paid through fiscal year 2027. Multi-year cloud service agreement commitments as of January 25, 2026, were $...
  - `NVDA_10K_2026.htm` @ char 203797: Source: FactSet financial data and analytics. 1/31/2021 1/30/2022 1/29/2023 1/28/2024 1/26/2025 1/25/2026 NVIDIA Corporation $ 100.00 $ 175.98 $ 157.05 $ 470...

### NVDA-numeric-03 (numeric)

- **Question:** What was NVIDIA's research and development expense for fiscal year 2026?
- **Expected:** 18,497,000,000 USD (us-gaap:ResearchAndDevelopmentExpense, shown as `18,497` in the filing)
- **Model answer:** I don't know. The provided text does not mention NVIDIA's research and development expense for fiscal year 2026.
- **Grader reason:** no amount found in answer
- **Retrieval hit:** False
- **Retrieved sources:**
  - `NVDA_10K_2026.htm` @ char 314805: (2) Includes $ 8.9 billion and $ 3.7 billion related to customer advances for fiscal years 2026 and 2025, respectively. 68 Table of Contents NVIDIA Corporati...
  - `NVDA_10K_2026.htm` @ char 320136: 95.2 billion, of which substantially all will be paid through fiscal year 2027. Multi-year cloud service agreement commitments as of January 25, 2026, were $...
  - `NVDA_10K_2026.htm` @ char 205472: Headquartered in Santa Clara, California, NVIDIA was incorporated in California in April 1993 and reincorporated in Delaware in April 1998. Recent Developmen...
  - `NVDA_10K_2026.htm` @ char 203797: Source: FactSet financial data and analytics. 1/31/2021 1/30/2022 1/29/2023 1/28/2024 1/26/2025 1/25/2026 NVIDIA Corporation $ 100.00 $ 175.98 $ 157.05 $ 470...
  - `NVDA_10K_2026.htm` @ char 303496: 5.2 billion, consisting of goodwill balances allocated to our Compute & Networking and Graphics reporting units of $ 4.8 billion and $ 370 million, respectiv...

### NVDA-numeric-07 (numeric)

- **Question:** What were NVIDIA's total assets at the end of fiscal year 2026?
- **Expected:** 206,803,000,000 USD (us-gaap:Assets, shown as `206,803` in the filing)
- **Model answer:** Unfortunately, the provided text does not explicitly state NVIDIA's total assets at the end of fiscal year 2026. However, we can infer some information from the notes to the consolidated financial statements. Note 6 mentions the components of amortizable intangible assets, but it does not provide a total for all assets. Note 7 discusses cash equivalents and marketable securities, but it does not provide a total for all assets either. However, Note 17 mentions the total long-lived assets, which consist of property and equipment, as $10,383 million as of January 25, 2026. To find the total as...
- **Grader reason:** first amount 10,383,000,000.00 not within 1% of 206,803,000,000.00
- **Retrieval hit:** False
- **Retrieved sources:**
  - `NVDA_10K_2026.htm` @ char 303496: 5.2 billion, consisting of goodwill balances allocated to our Compute & Networking and Graphics reporting units of $ 4.8 billion and $ 370 million, respectiv...
  - `NVDA_10K_2026.htm` @ char 311137: 25 %, 18 %, and 13 % of our accounts receivable balance as of January 25, 2026. Two direct customers accounted for 17 % and 16 % of our accounts receivable b...
  - `NVDA_10K_2026.htm` @ char 314805: (2) Includes $ 8.9 billion and $ 3.7 billion related to customer advances for fiscal years 2026 and 2025, respectively. 68 Table of Contents NVIDIA Corporati...
  - `NVDA_10K_2026.htm` @ char 203797: Source: FactSet financial data and analytics. 1/31/2021 1/30/2022 1/29/2023 1/28/2024 1/26/2025 1/25/2026 NVIDIA Corporation $ 100.00 $ 175.98 $ 157.05 $ 470...
  - `NVDA_10K_2026.htm` @ char 347526: 31,376 12,990 8,575 Gaming 16,042 11,350 10,447 Professional Visualization 3,191 1,878 1,553 Automotive 2,349 1,694 1,091 OEM and Other 619 389 306 Total rev...

### AAPL-text-03 (text)

- **Question:** Where is Apple's headquarters located?
- **Expected:** "The Company’s headquarters is located in Cupertino, California." (key terms: ['Cupertino'])
- **Model answer:** I don't know. The provided text does not mention the location of Apple's headquarters.
- **Grader reason:** missing key terms: ['Cupertino']
- **Retrieval hit:** False
- **Retrieved sources:**
  - `AAPL_10K_2026.htm` @ char 211555: Substantially all of the Company’s hardware products are manufactured by outsourcing partners that are located primarily in China mainland, India, Japan, Sou...
  - `AAPL_10K_2026.htm` @ char 50296: Apple Inc. | 2026 Form 10-K | 6 Many of the Company’s operations, retail stores, data centers and other facilities, as well as critical business operations o...
  - `AAPL_10K_2026.htm` @ char 80917: Apple Inc. | 2026 Form 10-K | 11 The Company depends on the performance of carriers and other resellers. The Company distributes its products and certain of ...
  - `AAPL_10K_2026.htm` @ char 25520: ® , which offers exclusive original content and live sports. Payment Services The Company offers payment services, including Apple Card ® , a co-branded cred...
  - `AAPL_10K_2026.htm` @ char 23720: ® is the Company’s spatial computer based on its visionOS ® operating system. Home includes Apple TV 4K ® , the Company’s media streaming and gaming device b...

### AAPL-text-05 (text)

- **Question:** To what amount per share did Apple raise its quarterly dividend in 2026?
- **Expected:** "raised its quarterly dividend from $0.26 to $0.27 per share beginning in May 2026" (key terms: ['0.27'])
- **Model answer:** I don't know. The provided text does not mention Apple raising its quarterly dividend in 2026.
- **Grader reason:** missing key terms: ['0.27']
- **Retrieval hit:** False
- **Retrieved sources:**
  - `AAPL_10K_2026.htm` @ char 178295: Apple Inc. | 2026 Form 10-K | 38 The following table shows disaggregated net sales, as well as the portion of total net sales that was previously deferred, f...
  - `AAPL_10K_2026.htm` @ char 139280: 26,820 $ 309.66 26,820 August 30, 2026 to September 26, 2026: Open market and privately negotiated purchases 21,065 $ 329.22 21,065 Total 81,767 $ 114,004 (1...
  - `AAPL_10K_2026.htm` @ char 187201: Apple Inc. | 2026 Form 10-K | 41 The notional amounts of the Company’s outstanding derivative instruments as of September 26, 2026 and September 27, 2025, we...
  - `AAPL_10K_2026.htm` @ char 205035: 14,773,260 15,116,786 15,550,061 Common stock repurchased ( 296,699 ) ( 401,672 ) ( 499,372 ) Common stock issued, net of shares withheld for employee taxes ...
  - `AAPL_10K_2026.htm` @ char 141107: September 2021 September 2022 September 2023 September 2024 September 2025 September 2026 Apple Inc. $ 100 $ 103 $ 118 $ 158 $ 178 $ 238 S&P 500 Index $ 100 ...

### AAPL-text-07 (text)

- **Question:** Which firm is Apple's independent registered public accounting firm?
- **Expected:** "The Company’s independent registered public accounting firm, Ernst & Young LLP, has issued an audit report on the Company’s internal control over financial reporting" (key terms: ['Ernst & Young'])
- **Model answer:** I don't know. The name of the firm is not mentioned in the provided text.
- **Grader reason:** missing key terms: ['Ernst & Young']
- **Retrieval hit:** False
- **Retrieved sources:**
  - `AAPL_10K_2026.htm` @ char 216435: $ 49,834 Apple Inc. | 2026 Form 10-K | 53 Report of Independent Registered Public Accounting Firm To the Shareholders and the Board of Directors of Apple Inc...
  - `AAPL_10K_2026.htm` @ char 245169: Date: November 3, 2026 Apple Inc. By: /s/ Kevan Parekh Kevan Parekh Senior Vice President, Chief Financial Officer Power of Attorney KNOW ALL PERSONS BY THES...
  - `AAPL_10K_2026.htm` @ char 170797: Apple Inc. | 2026 Form 10-K | 36 Apple Inc. Notes to Consolidated Financial Statements Note 1 – Summary of Significant Accounting Policies Basis of Presentat...
  - `AAPL_10K_2026.htm` @ char 38890: Apple Inc. | 2026 Form 10-K | 4 Business Seasonality and Product Introductions The Company has historically experienced higher net sales in its first quarter...
  - `AAPL_10K_2026.htm` @ char 187201: Apple Inc. | 2026 Form 10-K | 41 The notional amounts of the Company’s outstanding derivative instruments as of September 26, 2026 and September 27, 2025, we...

### MSFT-text-04 (text)

- **Question:** How much remained of Microsoft's $60 billion share repurchase program as of June 30, 2026?
- **Expected:** "As of June 30, 2026, $40.6 billion remained of our $60 billion share repurchase program." (key terms: ['40.6 billion'])
- **Model answer:** According to the table in the context, the total amount of shares repurchased under the share repurchase programs as of June 30, 2026 was 36 million shares with an amount of $16,719 million. Since the question is asking for the amount remaining of the $60 billion share repurchase program, we need to subtract the total amount spent from the initial amount. However, the table does not provide the total amount spent under all share repurchase programs. However, we can find the total amount spent under the share repurchase programs approved on September 16, 2024, which was used for shares repur...
- **Grader reason:** missing key terms: ['40.6 billion']
- **Retrieval hit:** False
- **Retrieved sources:**
  - `MSFT_10K_2026.htm` @ char 307194: billion remained of this $ 60.0 billion share repurchase program. We repurchased the following shares of common stock under the share repurchase programs: (I...
  - `MSFT_10K_2026.htm` @ char 283923: $ 21,969 15 years Following are the supplemental consolidated financial results of Microsoft Corporation on an unaudited pro forma basis, as if the acquisiti...
  - `MSFT_10K_2026.htm` @ char 322728: Long-lived assets, excluding financial instruments and tax assets, classified by the location of the controlling statutory company and with countries over 10...
  - `MSFT_10K_2026.htm` @ char 37822: 3.6 trillion based on the closing sale price as reported on the NASDAQ National Market System. As of July 23, 2026, there were 7,425,545,491 shares of common...
  - `MSFT_10K_2026.htm` @ char 320890: (In millions) Year Ended June 30, 2026 2025 2024 United States (a) $ 170,794 $ 144,546 $ 124,704 Other countries 161,045 137,178 120,418 Total $ 331,839 $ 28...

### NVDA-text-01 (text)

- **Question:** Approximately how many employees did NVIDIA have at the end of fiscal year 2026, and in how many countries?
- **Expected:** "As of the end of fiscal year 2026, we had approximately 42,000 employees in 38 countries" (key terms: ['42,000', '38'])
- **Model answer:** I don't know. The provided text does not mention the number of employees NVIDIA had at the end of fiscal year 2026 or the number of countries where they have operations.
- **Grader reason:** missing key terms: ['42,000', '38']
- **Retrieval hit:** False
- **Retrieved sources:**
  - `NVDA_10K_2026.htm` @ char 314805: (2) Includes $ 8.9 billion and $ 3.7 billion related to customer advances for fiscal years 2026 and 2025, respectively. 68 Table of Contents NVIDIA Corporati...
  - `NVDA_10K_2026.htm` @ char 347526: 31,376 12,990 8,575 Gaming 16,042 11,350 10,447 Professional Visualization 3,191 1,878 1,553 Automotive 2,349 1,694 1,091 OEM and Other 619 389 306 Total rev...
  - `NVDA_10K_2026.htm` @ char 205472: Headquartered in Santa Clara, California, NVIDIA was incorporated in California in April 1993 and reincorporated in Delaware in April 1998. Recent Developmen...
  - `NVDA_10K_2026.htm` @ char 223511: 40 Table of Contents Concentration of Revenue We refer to customers who purchase products directly from NVIDIA as direct customers, such as AIBs, distributor...
  - `NVDA_10K_2026.htm` @ char 345925: We refer to customers who purchase products directly from NVIDIA as direct customers, such as AIBs, distributors, ODMs, OEMs, CSPs, AI model makers, and syst...

### NVDA-text-05 (text)

- **Question:** Approximately how many NVIDIA employees are located in the region in and around Israel?
- **Expected:** "including the health and safety of our approximately 6,000 employees in the region" (key terms: ['6,000'])
- **Model answer:** I don't know. The provided text does not mention the number of NVIDIA employees located in the region in and around Israel.
- **Grader reason:** missing key terms: ['6,000']
- **Retrieval hit:** False
- **Retrieved sources:**
  - `NVDA_10K_2026.htm` @ char 205472: Headquartered in Santa Clara, California, NVIDIA was incorporated in California in April 1993 and reincorporated in Delaware in April 1998. Recent Developmen...
  - `NVDA_10K_2026.htm` @ char 223511: 40 Table of Contents Concentration of Revenue We refer to customers who purchase products directly from NVIDIA as direct customers, such as AIBs, distributor...
  - `NVDA_10K_2026.htm` @ char 39712: Data Center The NVIDIA Data Center platform is focused on accelerating compute-intensive workloads, such as AI, data processing, graphics, robotics, and scie...
  - `NVDA_10K_2026.htm` @ char 345925: We refer to customers who purchase products directly from NVIDIA as direct customers, such as AIBs, distributors, ODMs, OEMs, CSPs, AI model makers, and syst...
  - `NVDA_10K_2026.htm` @ char 37803: Gamers choose NVIDIA GPUs to enjoy immersive, increasingly cinematic virtual worlds. In addition to serving the growing number of gamers, the market for PC G...

### NVDA-text-06 (text)

- **Question:** When did public trading of NVIDIA's common stock begin?
- **Expected:** "Public trading of our common stock began on January 22, 1999." (key terms: ['January 22', '1999'])
- **Model answer:** I don't know. The provided text does not mention when public trading of NVIDIA's common stock began.
- **Grader reason:** missing key terms: ['January 22', '1999']
- **Retrieval hit:** False
- **Retrieved sources:**
  - `NVDA_10K_2026.htm` @ char 203797: Source: FactSet financial data and analytics. 1/31/2021 1/30/2022 1/29/2023 1/28/2024 1/26/2025 1/25/2026 NVIDIA Corporation $ 100.00 $ 175.98 $ 157.05 $ 470...
  - `NVDA_10K_2026.htm` @ char 299961: 192 million shares of our common stock could be issued pursuant to stock awards granted under the 2007 Plan, and 1.3 billion shares were available for future...
  - `NVDA_10K_2026.htm` @ char 309199: Jan 25, 2026 (In millions) Less than one year $ 20,427 Due in 1 - 5 years 19,093 Total $ 39,520 Note 8 - Non-marketable Equity Securities Our non-marketable ...
  - `NVDA_10K_2026.htm` @ char 205472: Headquartered in Santa Clara, California, NVIDIA was incorporated in California in April 1993 and reincorporated in Delaware in April 1998. Recent Developmen...
  - `NVDA_10K_2026.htm` @ char 32944: NVIDIA has a platform strategy, bringing together hardware, systems, software, algorithms, libraries, AI models and training data sets, and services to creat...
