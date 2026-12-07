"""Read agency definitions of enforcement proceedings. Write the excerpts and questions for the model."""


from us.build.resources import connect, required_path
from us.build.atomic import atomic_open, atomic_path
import duckdb, json, os, re, collections

J = str(required_path('ACTION_DEFINITIONS_OUTPUT'))
DEFS = str(required_path('ACTION_DEFINITIONS_INPUTS'))
os.makedirs(os.path.join(J, 'work'), exist_ok=True)
LANES = ['labor_transport', 'health_env', 'securities_other', 'banking_trade', 'manual']
FETCHED = '2026-11-08'


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


defs = {}
for lane in LANES:
    for d in json.load(open(f'{DEFS}/{lane}/definitions.json', encoding='utf-8')):
        d['lane'] = lane
        if d.get('found'):
            text = norm(open(f"{DEFS}/{lane}/{d['raw_file']}", encoding='utf-8', errors='replace').read())
            if not all(norm(p) in text for p in d['quote'].split(' ... ')):
                raise SystemExit('quote not in its file: ' + d['key'])
        defs[d['key']] = d


D, H, N = 'agency definition', 'house rule', 'house rule, no agency definition found'
KEY = {

 'msha:citation': ('inspection_finding', 'R7', H, 'a citation records a violation found at an inspection; the penalty is assessed separately (R4 when assessed)'),
 'msha:order': ('administrative_order', 'R5', D, 'withdrawal order directing persons out of an area (Mine Act 104(b), 104(d), 107(a)); R4 when a penalty is assessed for the violation'),
 'msha:safeguard': ('inspection_finding', 'R7', H, 'notice to provide a safeguard recorded at an inspection; R4 when assessed'),
 'msha:notice': ('warning', 'R6', D, 'notice of conditions to the operator with no sanction of its own; R4 when assessed'),
 'msha:written_notice': ('other', 'R8', D, "MSHA's field definition: a written notice under 103(g) is a miner's or agent's complaint to MSHA, not an MSHA action"),

 'osha:inspection_with_citation': ('inspection_finding', 'R7', H, 'inspection with citations; administrative_penalty when a penalty is assessed (R4); inspection type and scope letters do not change the tier'),
 'whd:compliance_action': ('inspection_finding', 'R7', H, 'concluded investigation with violations or back wages found; back wages are owed to workers, not a penalty; R4 when a civil money penalty is assessed'),

 'fra:civil_penalty_case_closed': ('administrative_penalty', 'R4', D, 'civil penalty case closed by settlement'),
 'fmcsa:closed_enforcement_case': ('administrative_penalty', 'R4', D, 'every closed case began with a Notice of Claim (a civil penalty claim) and closed by payment, settlement or default order; a case with no amount on file is still a penalty case'),
 'phmsa:notice_of_probable_violation': ('administrative_order', 'R5', D, 'opens a proceeding charging a probable violation and proposing a compliance order and/or penalty (49 CFR 190.207); R4 when a penalty is assessed'),
 'phmsa:notice_of_amendment': ('administrative_order', 'R5', D, 'opens a proceeding that ends in an order directing amendment of plans (49 CFR 190.206); PHMSA keeps the warning letter (190.205) as a separate instrument'),
 'phmsa:warning_letter': ('warning', 'R6', D, 'warning letter (49 CFR 190.205)'),
 'phmsa:corrective_action_order': ('administrative_order', 'R5', D, 'order directing corrective action'),
 'phmsa:safety_order': ('administrative_order', 'R5', D, 'order directing action'),
 'phmsa:hazmat_ticket': ('administrative_penalty', 'R4', D, 'civil penalty ticket'),
 'phmsa:hazmat_case': ('administrative_penalty', 'R4', D, 'civil penalty case'),
 'nhtsa:consent_order': ('administrative_penalty', 'R4', H, 'consent order with a civil penalty'),
 'uscg:deficiency': ('inspection_finding', 'R7', D, 'deficiency recorded at a vessel exam'),
 'tsa:warning_notice': ('warning', 'R6', D, 'warning notice'),
 'tsa:letter_of_correction': ('warning', 'R6', D, 'letter of correction'),
 'tsa:counseling': ('warning', 'R6', N, 'counseling: a non-penalty disposition'),
 'tsa:notice_of_noncompliance': ('warning', 'R6', D, 'notice of noncompliance'),
 'tsa:consent_order': ('administrative_penalty', 'R4', D, 'consent order disposing of a civil penalty case (49 CFR 1503.423)'),
 'tsa:civil_penalty_assessed': ('administrative_penalty', 'R4', D, 'civil penalty assessed'),
 'tsa:pending': ('administrative_penalty', 'R4', D, 'notice of proposed civil penalty, case pending: the notice names a sum that becomes the order unless contested'),
 'tsa:final_decision_and_order': ('administrative_penalty', 'R4', D, 'final decision upholding a civil penalty'),

 **{k: ('inspection_finding', 'R7', D, 'violation recorded against a drinking water system; not a sanction')
    for k in ('epa:sdwa_violation', 'epa:sdwa_mcl', 'epa:sdwa_mrdl', 'epa:sdwa_tt', 'epa:sdwa_monitoring', 'epa:sdwa_reporting', 'epa:sdwa_other', 'epa:sdwa_mr')},
 'epa:rcra_violation': ('inspection_finding', 'R7', D, 'violation determined by EPA or a state; not a sanction'),
 'epa:air_frv': ('inspection_finding', 'R7', D, 'federally reportable violation, a compliance determination'),
 'epa:air_hpv': ('inspection_finding', 'R7', D, 'high priority violation, a compliance determination'),
 'epa:fec_administrative_formal': ('administrative_order', 'R5', D, 'formal administrative enforcement action; R4 when a penalty is assessed'),
 'epa:fec_judicial': ('civil_judicial', 'R2', D, 'judicial case referred to DOJ and filed in court'),

 'fda:nai': ('inspection_finding', 'R7', N, 'inspection classification: no action indicated'),
 'fda:vai': ('inspection_finding', 'R7', D, 'inspection classification: voluntary action indicated'),
 'fda:oai': ('inspection_finding', 'R7', D, 'inspection classification: official action indicated (the action itself is a separate record)'),
 'fda:form_483_citation': ('inspection_finding', 'R7', D, 'inspectional observation (Form 483)'),
 'fda:warning_letter': ('warning', 'R6', D, 'warning letter'),
 'fda:injunction': ('civil_judicial', 'R2', D, 'injunction sought in federal court'),
 'fda:seizure': ('civil_judicial', 'R2', D, 'seizure by court process (21 U.S.C. 334)'),
 'fda:import_refusal': ('administrative_order', 'R5', D, 'refusal of admission of an import'),

 'cpsc:notice_of_violation': ('warning', 'R6', D, 'notice of violation (letter of advice) asking for corrective action; no sanction'),
 'cpsc:correct_future_production': ('warning', 'R6', D, 'corrective action requested in a notice of violation'),
 'cpsc:stop_sale_cfp': ('warning', 'R6', D, 'corrective action requested in a notice of violation'),
 'cpsc:consumer_level_recall': ('warning', 'R6', D, 'corrective action requested in a notice of violation'),
 'cpsc:distribution_level_recall': ('warning', 'R6', D, 'corrective action requested in a notice of violation'),
 'cpsc:seize': ('administrative_order', 'R5', D, 'imported product refused and seized at the port'),
 'cpsc:recondition': ('administrative_order', 'R5', D, 'disposition of an import refused admission, reconditioned under supervision (Regulated Products Handbook ch. 7)'),
 'cpsc:export': ('administrative_order', 'R5', D, 'disposition of an import refused admission: exported under supervision'),
 'cpsc:stop_operating': ('warning', 'R6', N, 'corrective action requested in a notice of violation'),
 'cpsc:correct_online_listing': ('warning', 'R6', N, 'corrective action requested in a notice of violation'),
 'cpsc:unilateral_notice': ('warning', 'R6', N, 'notice of violation'),
 'cpsc:release': ('warning', 'R6', N, 'corrective action field value; no sanction named'),

 'fsis:noie': ('warning', 'R6', D, 'notice of intended enforcement: notice before a suspension or withholding'),
 'fsis:suspension': ('administrative_order', 'R5', D, 'suspension of inspection'),
 'fsis:withholding': ('administrative_order', 'R5', D, 'withholding of marks of inspection'),
 'fsis:administrative_action': ('administrative_order', 'R5', D, 'withholding or suspension (9 CFR 500)'),
 'fsis:notice_of_warning': ('warning', 'R6', D, 'notice of warning'),
 'fsis:prohibited_activity_notice': ('administrative_order', 'R5', N, 'notice of prohibited activity'),
 'fsis:food_safety_adjudicatory': ('administrative_order', 'R5', H, 'adjudicatory action to refuse or withdraw inspection (9 CFR 500.6)'),
 'fsis:withdrawal_unfitness': ('exclusion_debarment', 'R3', D, 'refusal or withdrawal of inspection, possibly indefinitely, for unfitness (21 U.S.C. 671): keeps the person out of the regulated business'),
 'fsis:exempt_action': ('administrative_order', 'R5', D, 'action against a custom exempt operation'),
 'fsis:admin_civil_penalty': ('administrative_penalty', 'R4', N, 'stipulated administrative civil penalty'),
 'fsis:criminal_action': ('criminal', 'R1', D, 'criminal action'),
 'fsis:pretrial_diversion': ('criminal', 'R1', N, 'pre-trial diversion in a criminal case'),
 'fsis:civil_injunction': ('civil_judicial', 'R2', D, 'civil injunction in court'),
 'fsis:civil_seizure': ('civil_judicial', 'R2', D, 'civil seizure in court'),
 'fsis:other_civil': ('civil_judicial', 'R2', N, 'other civil court action'),

 'aphis:official_warning': ('warning', 'R6', D, 'official warning'),
 'aphis:administrative_complaint': ('other', 'R8', D, 'complaint that opens an adjudication; no sanction yet'),
 'aphis:order_to_show_cause': ('other', 'R8', D, 'order to show cause; no sanction yet'),
 'aphis:consent_decision': ('administrative_order', 'R5', D, 'consent decision and order; R4 when a penalty is assessed'),
 'aphis:decision_and_order': ('administrative_order', 'R5', D, 'decision and order; R4 when a penalty is assessed'),
 'aphis:settlement_agreement': ('administrative_penalty', 'R4', D, 'settlement agreement with a civil penalty'),
 'aphis:suspension': ('administrative_order', 'R5', D, 'license suspension'),
 'aphis:confiscation': ('administrative_order', 'R5', D, 'confiscation of animals'),

 'noaa:nova': ('other', 'R8', D, "UNSETTLED: the loader's label 'Charged (NOVA, NOPS or written warning)' lumps three instruments the definitions tier differently (NOVA R4, NOPS R5, written warning R6). With a NOVA amount the row is R4 (the proposed sum counts); with no amount the instrument is not named on the row (58 are written warnings by noaa_case.written_warning, 281 are open cases with no NOVA, NOPS or warning recorded), so it falls to R8 until the load splits the label"),
 'noaa:settlement': ('administrative_penalty', 'R4', D, 'settled'),
 'noaa:default_final_decision': ('administrative_penalty', 'R4', D, 'NOVA became the final assessment by default'),
 'noaa:paid': ('administrative_penalty', 'R4', D, 'NOVA paid'),
 'noaa:dismissed_withdrawn': ('other', 'R8', N, 'dismissed or withdrawn'),
 'noaa:returned_to_ole': ('other', 'R8', N, 'returned to the enforcement office; no outcome'),
 'noaa:no_resolution_stated': ('other', 'R8', N, 'no resolution stated'),

 'sec:litigation_release': ('civil_judicial', 'R2', D, 'release about a civil action filed in federal court'),
 'sec:ap_settled_order': ('administrative_order', 'R5', D, 'settled administrative order with findings and sanctions; R4 when a penalty is ordered'),
 'sec:ap_litigated_oip': ('other', 'R8', D, 'order instituting proceedings in a litigated matter: starts the proceeding (17 CFR 201.200); no sanction yet'),
 'sec:ap_follow_on_bar': ('exclusion_debarment', 'R3', D, 'bar or suspension from association with brokers, dealers, advisers (Exchange Act 15(b)(6))'),
 'sec:ap_12j': ('administrative_order', 'R5', D, 'suspension or revocation of the registration of a class of securities (Exchange Act 12(j)); not a bar of a person'),
 'sec:ap_102e': ('exclusion_debarment', 'R3', D, 'denial of the privilege of appearing or practicing before the Commission (17 CFR 201.102(e))'),
 'sec:ap_stop_order': ('administrative_order', 'R5', D, 'stop order suspending a registration statement'),

 'cftc:administrative_order': ('administrative_order', 'R5', D, 'Commission order (usually settled, with findings and remedial sanctions); R4 with money'),
 'cftc:complaint': ('civil_judicial', 'R2', H, 'complaint in federal district court (the CFTC also files administrative complaints; these rows are labeled from court filings on the press release)'),
 'cftc:judgment': ('civil_judicial', 'R2', D, 'court judgment, injunction or opinion'),
 'cftc:statutory_restraining_order': ('civil_judicial', 'R2', D, 'statutory restraining order or asset freeze issued by a court'),
 'cftc:initial_decision': ('administrative_order', 'R5', D, 'initial decision of an administrative law judge; R4 with money'),
 'cftc:notice_of_intent': ('other', 'R8', D, 'notice of intent (to revoke or deny registration): charge only'),
 'cftc:whistleblower_award': ('other', 'R8', D, 'whistleblower award order: not an action against the respondent'),
 'cftc:enforcement_advisory': ('other', 'R8', D, 'advisory: guidance, not an enforcement result'),
 'cftc:non_prosecution_agreement': ('other', 'R8', D, 'non-prosecution agreement: the Division will not recommend an enforcement action'),
 'cftc:press_release': ('other', 'R8', D, 'press release with no linked order; the record names no instrument'),
 'cftc:non_enforcement_document': ('other', 'R8', N, 'report, statement, guidance, Federal Register notice or other non-enforcement document linked from the release'),
 'cftc:unlabeled': ('other', 'R8', N, "the label read as action_type is a respondent or program name, not an instrument; R4 when the record carries a penalty"),
 'cftc:criminal_indictment': ('criminal', 'R1', D, 'indictment returned in a parallel criminal case (read from the release)'),
 'cftc:criminal_information': ('criminal', 'R1', D, 'criminal information filed by a U.S. Attorney (read from the release)'),

 'fec:reason_to_believe': ('other', 'R8', D, "'reason to believe' only opens an investigation (FEC policy); no finding that a violation occurred"),
 'fec:reason_to_believe_nfa': ('warning', 'R6', H, 'reason to believe found, no further action taken: the respondent is told of the finding, no sanction'),
 'fec:probable_cause': ('warning', 'R6', D, 'probable cause to believe a violation occurred; no sanction recorded'),
 'fec:conciliation_pre_probable_cause': ('administrative_order', 'R5', D, 'conciliation agreement; R4 when it carries a civil penalty'),
 'fec:conciliation_probable_cause': ('administrative_order', 'R5', D, 'conciliation agreement after probable cause; R4 when it carries a civil penalty'),
 'fec:conciliation_agreement': ('administrative_order', 'R5', D, 'conciliation agreement (archived record without an amount)'),
 'fec:civil_penalty': ('administrative_penalty', 'R4', D, 'civil penalty (archived record)'),
 'fec:dismiss_with_caution': ('warning', 'R6', D, 'dismissal with a caution or admonishment'),
 'fec:dismiss_prosecutorial_discretion': ('other', 'R8', D, 'dismissal'),
 'fec:dismissed_low_rated': ('other', 'R8', D, 'dismissal of a low-rated matter'),
 'fec:dismissed_stale': ('other', 'R8', N, 'dismissal of a stale matter'),
 'fec:dismissed_other': ('other', 'R8', D, 'dismissal'),
 'fec:no_reason_to_believe': ('other', 'R8', D, 'no reason to believe'),
 'fec:no_probable_cause': ('other', 'R8', D, 'no probable cause'),
 'fec:take_no_further_action': ('other', 'R8', D, 'no further action'),
 'fec:litigation': ('civil_judicial', 'R2', D, 'FEC civil suit in federal court'),
 'fec:no_jurisdiction': ('other', 'R8', N, 'closed for lack of jurisdiction'),
 'fec:knowing_and_willful': ('other', 'R8', D, 'archived label; no sanction recorded on the row'),
 'fec:complaint': ('other', 'R8', D, 'complaint to the FEC; no outcome'),
 'fec:none_recorded': ('other', 'R8', N, 'no disposition recorded'),

 'ftc:part2_consent': ('administrative_order', 'R5', D, 'administrative consent order (16 CFR 2.31 to 2.34)'),
 'ftc:part3_complaint': ('other', 'R8', D, 'administrative complaint opening a Part 3 adjudication; the order, if any, comes at the end'),
 'ftc:federal_court': ('civil_judicial', 'R2', D, 'suit in federal court (FTC Act 13(b))'),
 'ftc:civil_penalties': ('civil_judicial', 'R2', D, 'civil penalty suit in federal court'),
 'ftc:civil_penalty_7a': ('civil_judicial', 'R2', D, 'Hart-Scott-Rodino civil penalty suit in federal court'),
 'ftc:administrative': ('administrative_order', 'R5', D, 'administrative case'),

 'fcc:nal': ('administrative_penalty', 'R4', D, 'notice of apparent liability: names a proposed forfeiture'),
 'fcc:forfeiture_order': ('administrative_penalty', 'R4', D, 'forfeiture order'),
 'fcc:memorandum_opinion_and_order': ('administrative_order', 'R5', N, 'Commission order'),

 'nrc:notice_of_violation': ('warning', 'R6', D, 'notice of violation with no civil penalty'),
 'nrc:white_finding': ('warning', 'R6', D, 'notice of violation with a White significance finding; no civil penalty'),
 'nrc:proposed_civil_penalty': ('administrative_penalty', 'R4', D, 'notice of violation and proposed imposition of civil penalty: names the sum'),
 'nrc:order_imposing_civil_penalty': ('administrative_penalty', 'R4', D, 'order imposing civil monetary penalty'),
 'nrc:confirmatory_order': ('administrative_order', 'R5', D, 'confirmatory order; R4 when it carries a civil penalty'),
 'nrc:prohibition_order': ('exclusion_debarment', 'R3', D, 'order prohibiting an individual from NRC-licensed activities'),
 'nrc:closing_letter': ('other', 'R8', N, 'letter closing the matter with no further action'),
 'nrc:order_other': ('other', 'R8', N, 'order of a kind the record does not name'),

 'ferc:civil_penalty_order': ('administrative_penalty', 'R4', D, 'civil penalty order or approved settlement with a penalty'),
 'ed:final_program_review_determination': ('administrative_order', 'R5', D, 'final program review determination (findings and required corrective actions)'),
 'ed:fine_action': ('administrative_penalty', 'R4', D, 'fine action (34 CFR 668.84)'),
 'ed:settlement_agreement': ('administrative_order', 'R5', N, 'program review closed by settlement agreement'),

 'frb:cease_and_desist': ('administrative_order', 'R5', D, 'cease and desist order'),
 'frb:written_agreement': ('administrative_order', 'R5', D, 'written agreement'),
 'frb:civil_money_penalty': ('administrative_penalty', 'R4', D, 'civil money penalty'),
 'frb:prohibition': ('exclusion_debarment', 'R3', D, 'prohibition from banking (12 U.S.C. 1818(e))'),
 'frb:notice_of_suspension': ('exclusion_debarment', 'R3', D, 'suspension of a person (12 U.S.C. 1818(g))'),
 'frb:notice_of_intent': ('other', 'R8', D, 'notice of intent: charging notice that sets a hearing (12 U.S.C. 1818(e)(4)); no sanction yet'),
 'frb:prompt_corrective_action': ('administrative_order', 'R5', D, 'prompt corrective action directive'),
 'frb:section_19_letter': ('exclusion_debarment', 'R3', D, 'letter to a convicted person giving notice of the automatic bar of FDI Act section 19 (12 U.S.C. 1829); same tier as the OCC 1829 notification'),
 'frb:interlocutory_review': ('other', 'R8', D, 'procedural order'),
 'frb:order_to_terminate_activities': ('administrative_order', 'R5', D, 'order to terminate activities'),
 'frb:consent_order': ('administrative_order', 'R5', D, 'consent order'),
 'frb:modification': ('administrative_order', 'R5', D, 'amendment or modification of an earlier order or agreement, tiered like it'),

 'occ:formal_agreement': ('administrative_order', 'R5', D, 'formal agreement'),
 'occ:cease_and_desist': ('administrative_order', 'R5', D, 'cease and desist order'),
 'occ:cd_restitution': ('administrative_order', 'R5', D, 'cease and desist order requiring restitution'),
 'occ:civil_money_penalty': ('administrative_penalty', 'R4', D, 'civil money penalty'),
 'occ:prohibition_removal': ('exclusion_debarment', 'R3', D, 'prohibition or removal order'),
 'occ:1829_notification': ('exclusion_debarment', 'R3', D, 'notice of the statutory bar after conviction (12 U.S.C. 1829)'),
 'occ:suspension_order': ('exclusion_debarment', 'R3', D, 'suspension of a person charged with a crime (12 U.S.C. 1818(g))'),
 'occ:notice_of_charges': ('other', 'R8', D, 'notice of charges: charging document; no sanction yet'),
 'occ:pca_directive': ('administrative_order', 'R5', D, 'prompt corrective action directive'),
 'occ:capital_directive': ('administrative_order', 'R5', D, 'capital directive'),
 'occ:safety_soundness_order': ('administrative_order', 'R5', D, 'safety and soundness order'),
 'occ:glba_agreement': ('administrative_order', 'R5', D, 'agreement under the Gramm-Leach-Bliley Act'),
 'occ:securities_enforcement_action': ('administrative_order', 'R5', D, 'securities enforcement order'),

 'fdic:cease_and_desist': ('administrative_order', 'R5', D, 'cease and desist or consent order'),
 'fdic:temporary_cease_and_desist': ('administrative_order', 'R5', D, 'temporary cease and desist order'),
 'fdic:personal_cease_and_desist': ('administrative_order', 'R5', D, 'personal cease and desist order'),
 'fdic:civil_money_penalty': ('administrative_penalty', 'R4', D, 'assessment of civil money penalty'),
 'fdic:removal_prohibition': ('exclusion_debarment', 'R3', D, 'removal or prohibition order'),
 'fdic:temporary_suspension_prohibition': ('exclusion_debarment', 'R3', D, 'suspension or prohibition of an indicted person'),
 'fdic:denial_to_serve': ('exclusion_debarment', 'R3', D, 'denial of a person to serve as senior executive officer'),
 'fdic:prompt_corrective_action': ('administrative_order', 'R5', D, 'prompt corrective action directive'),
 'fdic:capital_directive': ('administrative_order', 'R5', D, 'capital directive'),
 'fdic:written_agreement': ('administrative_order', 'R5', D, 'written agreement'),
 'fdic:cross_guaranty': ('administrative_order', 'R5', D, 'assessment of cross-guarantee liability for FDIC losses: an order to pay, not a penalty and not for misconduct'),
 'fdic:restitution': ('administrative_order', 'R5', D, 'order for restitution'),
 'fdic:safety_soundness_order': ('administrative_order', 'R5', D, 'safety and soundness order'),
 'fdic:involuntary_termination': ('administrative_order', 'R5', D, 'involuntary termination of deposit insurance for unsafe practices or violations (12 U.S.C. 1818(a)): an agency sanction order'),
 'fdic:voluntary_termination': ('other', 'R8', D, 'voluntary termination of deposit insurance: not enforcement'),
 'fdic:termination_after_transfer': ('other', 'R8', N, 'termination of insurance after deposits moved: not enforcement'),
 'fdic:temporary_suspension_insurance': ('administrative_order', 'R5', D, 'temporary suspension of deposit insurance (12 U.S.C. 1818(a)(8)): an agency sanction order'),
 'fdic:section_19': ('other', 'R8', D, 'application for consent to employ a convicted person: not enforcement'),
 'fdic:denial_acquisition_control': ('other', 'R8', D, 'denial of a change in control: licensing, not enforcement'),
 'fdic:receiver': ('other', 'R8', D, 'receivership appointment: resolution, not enforcement'),
 'fdic:other_action': ('other', 'R8', N, 'other action or blank type'),

 'fincen:civil_money_penalty': ('administrative_penalty', 'R4', D, 'assessment of civil money penalty'),
 'fincen:no_text': ('other', 'R8', N, 'scanned order with no text; instrument unknown'),
 'cfpb:administrative_proceeding': ('administrative_order', 'R5', D, 'administrative consent order; R4 with a penalty'),
 'cfpb:civil_action': ('civil_judicial', 'R2', D, 'civil action in federal court'),
 'ofac:finding_of_violation': ('warning', 'R6', D, 'final determination that a violation occurred, with no penalty; same tier as an NRC notice of violation without penalty'),
 'ofac:penalty_notice': ('administrative_penalty', 'R4', D, 'penalty notice'),
 'ofac:settlement': ('administrative_penalty', 'R4', D, 'settlement with a civil penalty'),
 'ofac:civil_penalty_listing': ('warning', 'R6', D, "OFAC's yearly chart lists penalties, settlements or findings of violation: a row with no amount is a finding of violation; R4 with an amount"),
 'bis:charging_letter': ('other', 'R8', D, 'charging letter: opens a proceeding'),
 'bis:decision_and_order': ('administrative_order', 'R5', D, 'decision and order; R4 with a penalty'),
 'bis:order_relating_to': ('administrative_order', 'R5', D, 'settlement order; R4 with a penalty'),
 'bis:denial_order_conviction': ('exclusion_debarment', 'R3', D, 'denial of the export privileges of a convicted person (15 CFR 766.25)'),
 'bis:temporary_denial_order': ('exclusion_debarment', 'R3', D, 'temporary denial of export privileges (15 CFR 766.24)'),
 'bis:other_order': ('administrative_order', 'R5', H, 'other order (often an order naming a related person, 15 CFR 766.23)'),
 'bis:no_text': ('other', 'R8', N, 'order text not available; instrument unknown'),
}
UPGRADE_EXEMPT = {'criminal', 'civil_judicial', 'exclusion_debarment'}
PROPOSED_COUNTS = {'noaa:nova'}

NO_UPGRADE = {'fdic:cross_guaranty'}


DEF_ALIAS = {'fec:reason_to_believe_nfa': 'fec:reason_to_believe', 'fec:none_recorded': None, 'noaa:no_resolution_stated': None,
             'nrc:order_other': None, 'cftc:non_enforcement_document': 'cftc:press_release', 'cftc:unlabeled': 'cftc:press_release',
             'fincen:no_text': None, 'bis:no_text': None, 'fdic:termination_after_transfer': None}


def has(s, *ws):
    return any(w.lower() in s.lower() for w in ws)


def classify(sl, ds, at):
    a = at or ''
    if sl == 'MSHA':
        return {'Citation': 'msha:citation', 'Order': 'msha:order', 'Safeguard': 'msha:safeguard', 'Notice': 'msha:notice', 'WrittenNo': 'msha:written_notice'}[a]
    if sl == 'DOL OSHA': return 'osha:inspection_with_citation'
    if sl == 'DOL WHD': return 'whd:compliance_action'
    if sl == 'EPA':
        if ds.startswith('ECHO SDWA'):
            for w, k in (('Maximum Contaminant', 'mcl'), ('Maximum Residual', 'mrdl'), ('Treatment Technique', 'tt'), ('Monitoring and Reporting', 'mr'),
                         ('Monitoring Violation', 'monitoring'), ('Reporting Violation', 'reporting'), ('Other Violation', 'other')):
                if w in a: return 'epa:sdwa_' + k
            return 'epa:sdwa_violation'
        if ds.startswith('ECHO RCRA'): return 'epa:rcra_violation'
        if ds.startswith('ECHO ICIS-Air'): return 'epa:air_hpv' if 'HPV' in a else 'epa:air_frv'
        if ds.startswith('ICIS-FE'): return 'epa:fec_judicial' if a.startswith('judicial') else 'epa:fec_administrative_formal'
    if sl == 'FDA citations': return 'fda:form_483_citation'
    if sl == 'FDA classifications': return {'NAI': 'fda:nai', 'VAI': 'fda:vai', 'OAI': 'fda:oai'}[a]
    if sl == 'FDA compliance actions': return {'Warning Letter': 'fda:warning_letter', 'Injunction': 'fda:injunction', 'Seizure': 'fda:seizure'}[a]
    if sl == 'FDA import refusals': return 'fda:import_refusal'
    if sl == 'USCG': return 'uscg:deficiency'
    if sl == 'FRA': return 'fra:civil_penalty_case_closed'
    if sl == 'FMCSA': return 'fmcsa:closed_enforcement_case'
    if sl == 'NHTSA': return 'nhtsa:consent_order'
    if sl == 'FERC': return 'ferc:civil_penalty_order'
    if sl == 'CPSC':
        if a == 'Seize': return 'cpsc:seize'
        if has(a, 'Stop Sale'): return 'cpsc:stop_sale_cfp'
        if has(a, 'Correct Future Production'): return 'cpsc:correct_future_production'
        if has(a, 'Distribution Level'): return 'cpsc:distribution_level_recall'
        if has(a, 'Recall'): return 'cpsc:consumer_level_recall'
        if has(a, 'Recondition'): return 'cpsc:recondition'
        if a == 'Export': return 'cpsc:export'
        if a == 'Stop Operating': return 'cpsc:stop_operating'
        if a == 'Correct Online Listing': return 'cpsc:correct_online_listing'
        if a == 'UNILATERAL NOTICE': return 'cpsc:unilateral_notice'
        if a == 'Release': return 'cpsc:release'
        return 'cpsc:notice_of_violation'
    if sl == 'FSIS':
        d = ds.lower()
        if d.startswith('notices of warning'): return 'fsis:notice_of_warning'
        if d.startswith('administrative enforcement'):
            if 'suspension' in a: return 'fsis:suspension'
            if 'withholding' in a: return 'fsis:withholding'
            if a.startswith('administrative action'): return 'fsis:administrative_action'
            return 'fsis:noie'
        for p, k in (('prohibited', 'prohibited_activity_notice'), ('food safety adjud', 'food_safety_adjudicatory'), ('withdrawal', 'withdrawal_unfitness'),
                     ('exempt', 'exempt_action'), ('administrative civil', 'admin_civil_penalty'), ('criminal', 'criminal_action'),
                     ('pre-trial', 'pretrial_diversion'), ('civil injunction', 'civil_injunction'), ('civil seizure', 'civil_seizure'), ('other civil', 'other_civil')):
            if d.startswith(p): return 'fsis:' + k
    if sl == 'FTC':
        if a.startswith('Civil Penalty (7a)'): return 'ftc:civil_penalty_7a'
        if a.startswith('Civil Penalt'): return 'ftc:civil_penalties'
        if a.startswith('Federal'): return 'ftc:federal_court'
        if a.startswith('Part 2'): return 'ftc:part2_consent'
        if a.startswith('Part 3'): return 'ftc:part3_complaint'
        if a == 'Administrative': return 'ftc:administrative'
    if sl == 'SEC':
        if ds == 'litigation releases': return 'sec:litigation_release'
        for w, k in (('12(j)', 'ap_12j'), ('102(e)', 'ap_102e'), ('follow-on', 'ap_follow_on_bar'), ('litigated', 'ap_litigated_oip'),
                     ('settled order', 'ap_settled_order'), ('stop order', 'ap_stop_order')):
            if w in a: return 'sec:' + k
    if sl == 'cfpb': return 'cfpb:civil_action' if a == 'Civil Action' else 'cfpb:administrative_proceeding'
    if sl == 'FCC':
        if a.startswith('Forfeiture Order'): return 'fcc:forfeiture_order'
        if a.startswith('Notice of Apparent'): return 'fcc:nal'
        if a.startswith('Memorandum'): return 'fcc:memorandum_opinion_and_order'
    if sl == 'NOAA':
        if a.startswith('Charged'): return 'noaa:nova'
        for w, k in (('settled', 'settlement'), ('default_final', 'default_final_decision'), ('(paid)', 'paid'), ('dismissed', 'dismissed_withdrawn'),
                     ('returned', 'returned_to_ole'), ('no_resolution', 'no_resolution_stated')):
            if w in a: return 'noaa:' + k
    if sl == 'OFAC':
        return {'finding_of_violation': 'ofac:finding_of_violation', 'penalty_notice': 'ofac:penalty_notice', 'settlement': 'ofac:settlement',
                'monthly_listing_pdf': 'ofac:civil_penalty_listing'}[a]
    if sl == 'BIS':
        return {'charging_letter': 'bis:charging_letter', 'decision_and_order': 'bis:decision_and_order', 'order_relating_to_respondent': 'bis:order_relating_to',
                'denial_order_conviction': 'bis:denial_order_conviction', 'temporary_denial_order': 'bis:temporary_denial_order',
                'other_order': 'bis:other_order', 'no_text': 'bis:no_text'}[a]
    if sl == 'USDA APHIS':
        if has(a, 'Warning'): return 'aphis:official_warning'
        if has(a, 'Complaint'): return 'aphis:administrative_complaint'
        if has(a, 'Show Cause'): return 'aphis:order_to_show_cause'
        if has(a, 'Settle'): return 'aphis:settlement_agreement'
        if has(a, 'Consent'): return 'aphis:consent_decision'
        if has(a, 'Decision'): return 'aphis:decision_and_order'
        if has(a, 'Suspension'): return 'aphis:suspension'
        if has(a, 'Confiscation'): return 'aphis:confiscation'
    if sl == 'PHMSA':
        if ds.startswith('hazmat'): return 'phmsa:hazmat_ticket' if a == 'Ticket' else 'phmsa:hazmat_case'
        return {'Notice of Probable Violation': 'phmsa:notice_of_probable_violation', 'Notice of Amendment': 'phmsa:notice_of_amendment',
                'Warning Letter': 'phmsa:warning_letter', 'Corrective Action Order': 'phmsa:corrective_action_order', 'Safety Order': 'phmsa:safety_order'}[a]
    if sl == 'NRC':
        if has(a, 'prohibition order', 'Order banning'): return 'nrc:prohibition_order'
        if has(a, 'order imposing civil penalty'): return 'nrc:order_imposing_civil_penalty'
        if has(a, 'onfirmatory'): return 'nrc:confirmatory_order'
        if has(a, 'proposed civil penalty', '/CP $'): return 'nrc:proposed_civil_penalty'
        if has(a, 'letter closing'): return 'nrc:closing_letter'
        if a.endswith(': order'): return 'nrc:order_other'
        if has(a, 'white'): return 'nrc:white_finding'
        if has(a, 'notice of violation', 'NOV'): return 'nrc:notice_of_violation'
    if sl == 'TSA':
        if a.startswith('TSA final decision'): return 'tsa:final_decision_and_order'
        return {'Assessed': 'tsa:civil_penalty_assessed', 'Consent Order': 'tsa:consent_order', 'Counseling': 'tsa:counseling',
                'Letter of Correction': 'tsa:letter_of_correction', 'Notice of Noncompliance': 'tsa:notice_of_noncompliance',
                'Pending': 'tsa:pending', 'Warning Notice': 'tsa:warning_notice'}[a.split(': ', 1)[1]]
    if sl == 'ED':
        if 'fine action' in a: return 'ed:fine_action'
        if 'settlement agreement' in a: return 'ed:settlement_agreement'
        return 'ed:final_program_review_determination'
    if sl == 'FEC':
        s = a.replace('Matter under review: ', '').replace('archived: ', '').lower()
        for w, k in (('pre probable cause', 'conciliation_pre_probable_cause'), ('conciliation: probable cause', 'conciliation_probable_cause'),
                     ('conciliation agreement', 'conciliation_agreement'), ('civil penalty', 'civil_penalty'), ('dismiss with caution', 'dismiss_with_caution'),
                     ('prosecutorial discretion', 'dismiss_prosecutorial_discretion'), ('low rated', 'dismissed_low_rated'), ('stale', 'dismissed_stale'),
                     ('no reason to believe', 'no_reason_to_believe'), ('no probable cause', 'no_probable_cause'),
                     ('reason to believe finding/no further', 'reason_to_believe_nfa'), ('reason to believe finding', 'reason_to_believe'),
                     ('probable cause to believe', 'probable_cause'), ('dismiss', 'dismissed_other'), ('no further action', 'take_no_further_action'),
                     ('no action', 'take_no_further_action'), ('litigation', 'litigation'), ('no jurisdiction', 'no_jurisdiction'),
                     ('knowing and willful', 'knowing_and_willful'), ('complaint', 'complaint'), ('none recorded', 'none_recorded')):
            if w in s.replace('-', ' '): return 'fec:' + k
    if sl == 'FDIC':
        if has(a, 'Removal/Prohibition'): return 'fdic:removal_prohibition'
        if has(a, 'Temporary Suspension/Prohibition'): return 'fdic:temporary_suspension_prohibition'
        if has(a, 'Denial of Application to Serve'): return 'fdic:denial_to_serve'
        if has(a, 'Civil Money Penalty', 'Call Report Penalty'): return 'fdic:civil_money_penalty'
        if has(a, 'Cease and Desist / Consent', 'Order to Cease and Desist') and not a.startswith('Temporary'): return 'fdic:cease_and_desist'
        if a.startswith('Temporary Order to Cease'): return 'fdic:temporary_cease_and_desist'
        if a == 'PC&D': return 'fdic:personal_cease_and_desist'
        for w, k in (('Prompt Corrective', 'prompt_corrective_action'), ('Capital Directive', 'capital_directive'), ('Cross Guaranty', 'cross_guaranty'),
                     ('Written Agreement', 'written_agreement'), ('Restitution', 'restitution'), ('Safety and Soundness', 'safety_soundness_order'),
                     ('Involuntary Termination', 'involuntary_termination'), ('Voluntary Termination', 'voluntary_termination'),
                     ('Temporary Suspension of Deposit', 'temporary_suspension_insurance'), ('Termination of', 'termination_after_transfer'),
                     ('Section 19', 'section_19'), ('Acquisition of Control', 'denial_acquisition_control'), ('Receiver', 'receiver'), ('Other Action', 'other_action')):
            if w in a: return 'fdic:' + k
    if sl == 'occ':
        for w, k in (('1829', '1829_notification'), ('Prohibition/Removal', 'prohibition_removal'), ('Suspension Order', 'suspension_order'),
                     ('Requiring Restitution', 'cd_restitution'), ('Cease-and-Desist', 'cease_and_desist'), ('Civil Money', 'civil_money_penalty'),
                     ('Formal Agreement', 'formal_agreement'), ('GLBA', 'glba_agreement'), ('Notice of Charges', 'notice_of_charges'),
                     ('Prompt Corrective', 'pca_directive'), ('Capital Directive', 'capital_directive'), ('Safety and Soundness', 'safety_soundness_order'),
                     ('Securities Enforcement', 'securities_enforcement_action')):
            if w in a: return 'occ:' + k
    if sl == 'fincen': return 'fincen:civil_money_penalty' if a.startswith('Assessment') else 'fincen:no_text'
    if sl == 'frb':
        if has(a, 'Prohibition'): return 'frb:prohibition'
        if a.startswith('Notice of Suspension'): return 'frb:notice_of_suspension'
        if has(a, 'Civil Money Penalty'): return 'frb:civil_money_penalty'
        if a.startswith('Amendment') or a == 'Modifications': return 'frb:modification'
        for w, k in (('Cease and Desist', 'cease_and_desist'), ('Written Agreement', 'written_agreement'), ('Prompt Corrective', 'prompt_corrective_action'),
                     ('Section 19', 'section_19_letter'), ('Interlocutory', 'interlocutory_review'), ('Terminate Activities', 'order_to_terminate_activities'),
                     ('Consent Order', 'consent_order'), ('Notice of Intent', 'notice_of_intent')):
            if w in a: return 'frb:' + k
    if sl == 'cftc':
        return classify_cftc(a)
    raise KeyError((sl, ds, at))


COURT = re.compile(r'Judg|Injunction|Complaint|Default|Asset Freeze|Opinion|Memorandum (and )?Order|Memorandum of Decision|Findings of Fact|'
                   r'Findings and Recommendations|Contempt|Statutory Restraining|Enforce Administrative Subpoena|^CFTC v\.|^New Jersey Court Order', re.I)
NONENF = re.compile(r'Advisory|Guidance|Cooperation|Manual|Annual Report|Strategic Plan|Statement|Fact Sheet|Highlights|Learn & Protect|Money Smart|'
                    r'RED List|Examples of Misconduct|Staff Letter|Enforcement Actions List|^\d+ FR \d|Whistleblower Alert|^Addendum|^Memorandum$', re.I)


def classify_cftc(a):
    if re.search(r'\bWB\b|-WB-|Whistleblower Award', a): return 'cftc:whistleblower_award'
    if a == 'Bill of Indictment': return 'cftc:criminal_indictment'
    if a == 'Information': return 'cftc:criminal_information'
    if a.startswith('Non-Prosecution'): return 'cftc:non_prosecution_agreement'
    if a.startswith('Enforcement Advisory'): return 'cftc:enforcement_advisory'
    if re.search(r'Press ?Release|^CFTC Charges|^Nine Florida|^South Florida|Alleges that', a, re.I): return 'cftc:press_release'
    if NONENF.search(a): return 'cftc:non_enforcement_document'
    if a.startswith('Notice of Intent') or a.startswith('Notice of intent'): return 'cftc:notice_of_intent'
    if a == 'Notice': return 'cftc:non_enforcement_document'
    if re.search(r'Statutory Restraining|Asset Freeze', a): return 'cftc:statutory_restraining_order'
    if re.search(r'Complaint', a) and not re.search(r'Judg', a): return 'cftc:complaint'
    if COURT.search(a): return 'cftc:judgment'
    if a.startswith('Initial Decision'): return 'cftc:initial_decision'
    if re.search(r'Order|Appeal Decision|^In the Matter of', a, re.I): return 'cftc:administrative_order'
    return 'cftc:unlabeled'


con = connect()
snapshot = str(required_path('RC_ENFORCEMENT_DB')).replace("'", "''")
con.execute(f"attach '{snapshot}' as enf (read_only)")
pairs = con.execute("""select dataset, action_type, string_agg(distinct source_label, '|' order by source_label) source_labels, count(*) n
    from enf.agency_action group by all""").fetchall()
rows = []
for ds, at, sls, n in pairs:
    keys = {classify(sl, ds, at) for sl in sls.split('|')}
    tiers = {KEY[k][0] for k in keys}
    if len(tiers) > 1:
        raise SystemExit(f'pair shared by agencies with different tiers: {ds!r} {at!r} {keys}')
    k = sorted(keys)[0]
    key_label = '|'.join(sorted(keys))
    tier, rule, basis, reason = KEY[k]
    dkey = DEF_ALIAS.get(k, k)
    d = defs.get(dkey) if dkey else None
    if d is not None and not d.get('found'):
        d_found = False
    else:
        d_found = d is not None
    if d_found and basis == N:
        basis = H
    if not d_found and basis == D:
        raise SystemExit('basis says definition but none found: ' + k)
    twp = tier if (tier in UPGRADE_EXEMPT or k in NO_UPGRADE) else 'administrative_penalty'
    rows.append(dict(
        dataset=ds, action_type=at, source_labels=sls, row_count=n, instrument_key=key_label, tier_settled=(k != 'noaa:nova'),
        tier=tier, tier_with_penalty=twp,
        penalty_test='penalty_assessed, penalty_paid or penalty_proposed above zero' if k in PROPOSED_COUNTS else 'penalty_assessed or penalty_paid above zero',
        tier_rule=rule, tier_basis=basis, tier_reason=reason,
        source_definition=(d['quote'] if d_found else 'not found'),
        source_term=(d.get('term') if d_found else None),
        source_document=(d.get('document') if d_found else None),
        source_url=(d.get('url') if d_found else None),
        source_definition_note=((d or {}).get('note') or None),
        definition_file=(f"definitions/{d['lane']}/{d['raw_file']}" if d_found else None),
        definition_fetched=(FETCHED if d_found else None),
    ))
lk = J + '/work/action_types_draft.json'
json.dump(rows, atomic_open(lk, 'w', encoding='utf-8'), ensure_ascii=False)
COLS0 = ("dataset:'varchar', action_type:'varchar', source_labels:'varchar', row_count:'bigint', instrument_key:'varchar', tier_settled:'boolean', tier:'varchar', "
         "tier_with_penalty:'varchar', penalty_test:'varchar', tier_rule:'varchar', tier_basis:'varchar', tier_reason:'varchar', "
         "source_definition:'varchar', source_term:'varchar', source_document:'varchar', source_url:'varchar', source_definition_note:'varchar', "
         "definition_file:'varchar', definition_fetched:'varchar'")
con.execute(f"create table lk as select * from read_json('{lk}', format='array', columns={{{COLS0}}})")


con.execute("""create table moved as
    select a.dataset, a.action_type, a.source_label, coalesce(a.tier, '(none)') old_tier, a.tier_rule_no,
           case when (coalesce(a.penalty_assessed,0) > 0 or coalesce(a.penalty_paid,0) > 0
                      or (l.instrument_key = 'noaa:nova' and coalesce(a.penalty_proposed,0) > 0)) then l.tier_with_penalty else l.tier end new_tier,
           count(*) n
    from enf.agency_action a join lk l on a.dataset = l.dataset and a.action_type is not distinct from l.action_type
    group by all""")
tot = con.execute('select sum(n) from moved').fetchone()[0]
assert tot == con.execute('select count(*) from enf.agency_action').fetchone()[0], 'join lost rows'

pair_cur = {(r[0], r[1]): r[2:] for r in con.execute("""select dataset, action_type,
        string_agg(old_tier || ' ' || cast(n as varchar), '; ' order by old_tier) cur,
        string_agg(distinct cast(tier_rule_no as varchar), ', ') rules,
        string_agg(new_tier || ' ' || cast(n as varchar), '; ' order by new_tier) newd,
        sum(case when old_tier <> new_tier then n else 0 end) changed_rows
    from (select dataset, action_type, old_tier, new_tier, min(tier_rule_no) tier_rule_no, sum(n) n from moved group by all) group by all""").fetchall()}

for r in rows:
    cur, rules, newd, ch = pair_cur[(r['dataset'], r['action_type'])]
    r['current_tiers'] = cur
    r['current_tier_rule_no'] = rules
    r['new_tiers_by_rows'] = newd
    r['rows_changing_tier'] = int(ch)
    r['tier_changed'] = ch > 0
    r['provenance'] = ('classification rule ' + r['tier_rule'] + ' applied to the agency document; '
                       + ('definition: quoted from ' + (r['source_url'] or '') + ', fetched 2026-11-08' if r['source_url'] else 'definition: none found (see tier_basis)'))
json.dump(rows, atomic_open(lk, 'w', encoding='utf-8'), ensure_ascii=False)
con.execute('drop table lk')
COLS = ("dataset:'varchar', action_type:'varchar', source_labels:'varchar', row_count:'bigint', instrument_key:'varchar', tier_settled:'boolean', tier:'varchar', "
        "tier_with_penalty:'varchar', penalty_test:'varchar', tier_rule:'varchar', tier_basis:'varchar', tier_reason:'varchar', "
        "source_definition:'varchar', source_term:'varchar', source_document:'varchar', source_url:'varchar', source_definition_note:'varchar', "
        "definition_file:'varchar', definition_fetched:'varchar', current_tiers:'varchar', current_tier_rule_no:'varchar', new_tiers_by_rows:'varchar', "
        "rows_changing_tier:'bigint', tier_changed:'boolean', provenance:'varchar'")
con.execute(f"create table action_types as select * from read_json('{lk}', format='array', columns={{{COLS}}}) order by dataset, action_type")
for ext, opt in (('parquet', "(format parquet, compression zstd)"), ('csv', "(header, delimiter ',')")):
    dest = f'{J}/action_types.{ext}'
    con.execute(f"copy action_types to '{dest}.part' {opt}")
    os.replace(dest + '.part', dest)
with atomic_path(f'{J}/work/tier_moves.csv') as _t:
    con.execute(f"copy (select old_tier, new_tier, sum(n) n from moved group by all order by all) to '{_t}' (header)")
with atomic_path(f'{J}/work/tier_moves_by_pair.csv') as _t:
    con.execute(f"""copy (select m.dataset, m.action_type, m.source_label, l.instrument_key, m.old_tier, m.new_tier, sum(m.n) n
        from moved m join action_types l on m.dataset = l.dataset and m.action_type is not distinct from l.action_type
        where m.old_tier <> m.new_tier group by all order by n desc) to '{_t}' (header)""")
TOT = """select tier, sum(b) rows_before, sum(a) rows_after, sum(a) - sum(b) change from
    (select old_tier tier, sum(n) b, 0 a from moved group by 1 union all select new_tier, 0, sum(n) from moved group by 1) group by 1 order by 2 desc"""
with atomic_path(f'{J}/work/tier_totals.csv') as _t:
    con.execute(f"copy ({TOT}) to '{_t}' (header)")
print('pairs', len(rows), 'rows', tot)
print(con.execute(TOT).fetchall())
print(con.execute("select count(*), sum(case when tier_changed then 1 else 0 end), sum(rows_changing_tier) from action_types").fetchall())
print(con.execute("select tier_basis, count(*), sum(row_count) from action_types group by 1").fetchall())
