"""
Management command to seed Trinity Aviation Academy assessments dataset.
Populates 24 EASA quizzes (6 Part-145 course quizzes, 18 Part-66 module quizzes) and 62 MCQ items.
Idempotent and atomic; automatically invokes seed_curriculum if prerequisite subjects are missing.
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

from project.assessments.models import Question, Quiz
from project.curriculum.models import Subject

ASSESSMENTS_SEED_DATA = [{'quizzes': [{'description': 'Comprehensive assessment on hazard identification, ALARP risk '
                              'matrix, and SHELL model.',
               'passing_score': 75,
               'question_count': 5,
               'questions': [{'correct_option': 1,
                              'explanation': 'ALARP means As Low As Reasonably Practicable, '
                                             'balancing risk reduction against practical '
                                             'feasibility and operational resources.',
                              'options': ['Always Low Altitude Route Planning',
                                          'As Low As Reasonably Practicable',
                                          'Aviation Legal Accountability & Regulatory Policy',
                                          'Automated Line Aircraft Reliability Protocol'],
                              'order': 1,
                              'text': 'In aviation safety risk assessment, what does the principle '
                                      '"ALARP" stand for?'},
                             {'correct_option': 2,
                              'explanation': 'In Hawkins SHELL model, Liveware (the human '
                                             'operator) sits at the core interacting with other '
                                             'entities.',
                              'options': ['Software', 'Hardware', 'Liveware', 'Environment'],
                              'order': 2,
                              'text': 'Which element of the SHELL model represents the human '
                                      'technician in the center of the aviation maintenance '
                                      'system?'},
                             {'correct_option': 1,
                              'explanation': 'Part 145.A.30(e) mandates that certifying and '
                                             'support staff undergo continuation training at least '
                                             'every 2 years.',
                              'options': ['Every 6 months',
                                          'Every 24 months (2 years)',
                                          'Every 5 years',
                                          'Once every 10 years'],
                              'order': 3,
                              'text': 'Under EASA regulations, what is the mandatory recurrent '
                                      'interval for Human Factors continuation training?'},
                             {'correct_option': 1,
                              'explanation': 'A Just Culture fosters transparent safety reporting '
                                             'by guaranteeing protection for genuine mistakes '
                                             'while sanctioning willful misconduct.',
                              'options': ['Punish all personnel involved in errors '
                                          'indiscriminately',
                                          'Encourage voluntary reporting while drawing a clear '
                                          'line between acceptable errors and willful violations',
                                          'Eliminate all internal disciplinary investigations',
                                          'Transfer safety liability exclusively to aircraft '
                                          'captains'],
                              'order': 4,
                              'text': 'What is the primary objective of a "Just Culture" in an '
                                      'approved maintenance organization?'},
                             {'correct_option': 0,
                              'explanation': 'Confirmation bias leads maintenance personnel to '
                                             'seek only information confirming their preexisting '
                                             'theory.',
                              'options': ['Confirmation bias',
                                          'Hindsight bias',
                                          'Sunk cost fallacy',
                                          'Availability heuristic'],
                              'order': 5,
                              'text': 'Which cognitive bias causes an engineer to notice evidence '
                                      'that confirms a diagnosis while ignoring contradictory '
                                      'signs?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: SMS Pillars & Human Factors'}],
  'subject_code': 'EASA-SMS-HF'},
 {'quizzes': [{'description': 'Verify comprehension of SFAR 88, TWA 800 findings, and nitrogen '
                              'inerting systems.',
               'passing_score': 75,
               'question_count': 4,
               'questions': [{'correct_option': 1,
                              'explanation': 'CDCCL defines airworthiness limitations to prevent '
                                             'ignition sources from ever developing inside fuel '
                                             'tanks.',
                              'options': ['Central Distribution Control Check List',
                                          'Critical Design Configuration Control Limitations',
                                          'Combustion Danger Check & Cleaning Log',
                                          'Continuous Design Calibration Control Loop'],
                              'order': 1,
                              'text': 'What does the acronym CDCCL stand for in aviation fuel tank '
                                      'airworthiness?'},
                             {'correct_option': 1,
                              'explanation': 'Air Separation Modules generate Nitrogen-Enriched '
                                             'Air (NEA) to reduce oxygen concentration below '
                                             'combustion levels.',
                              'options': ['Carbon Dioxide',
                                          'Nitrogen-Enriched Air (NEA)',
                                          'Argon',
                                          'Helium'],
                              'order': 2,
                              'text': 'Which gas is predominantly used in commercial aircraft '
                                      'Flammability Reduction Systems (FRS) to inert fuel tanks?'},
                             {'correct_option': 1,
                              'explanation': 'CDCCL tasks require strict compliance and detailed '
                                             'documentation to preserve the original certification '
                                             'baseline.',
                              'options': ['Conducted without documentation if visual inspection '
                                          'passes',
                                          'Explicitly identified in task cards and completed '
                                          'strictly in accordance with CDCCL instructions',
                                          'Reported to air traffic control before refuelling',
                                          'Inspected only during C-checks'],
                              'order': 3,
                              'text': 'Any maintenance action that alters a CDCCL feature must '
                                      'be:'},
                             {'correct_option': 0,
                              'explanation': 'Fuel tank bonding jumpers must remain below 0.005 '
                                             'ohms to safely dissipate static and lightning '
                                             'energy.',
                              'options': ['Less than 0.005 ohms (5 milliohms)',
                                          '50 ohms',
                                          '1,000 ohms',
                                          '10 ohms'],
                              'order': 4,
                              'text': 'The maximum allowable electrical bonding jumper resistance '
                                      'across fuel lines is typically:'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: CDCCL & Flammability Prevention'}],
  'subject_code': 'EASA-FTS-PH2'},
 {'quizzes': [{'description': 'Assess knowledge of wire chafing, clamp cushion deformation, and '
                              'conduit protection.',
               'passing_score': 75,
               'question_count': 4,
               'questions': [{'correct_option': 1,
                              'explanation': 'Drip loops ensure gravity pulls fluid down and away '
                                             'from sensitive multi-pin electrical connectors.',
                              'options': ['To allow extra length for emergency splicing',
                                          'To prevent moisture and condensation from draining into '
                                          'the connector plug',
                                          'To reduce RF radiation',
                                          'To provide aerodynamic cooling'],
                              'order': 1,
                              'text': 'Why must drip loops be provided in electrical wire '
                                      'harnesses near connectors?'},
                             {'correct_option': 0,
                              'explanation': 'AMC 20-22 specifies a minimum clearance of 50 mm (2 '
                                             'inches) to prevent arcing and puncture hazards.',
                              'options': ['50 mm (2 inches) where practicable',
                                          '2 mm',
                                          '200 mm',
                                          'Zero separation if nylon sleeves are installed'],
                              'order': 2,
                              'text': 'What is the standard recommended minimum physical '
                                      'separation between an electrical wire bundle and hydraulic '
                                      'or fuel lines?'},
                             {'correct_option': 1,
                              'explanation': 'Metallic shavings and swarf left on wire bundles '
                                             'lead to electrical arc tracking and catastrophic '
                                             'fires.',
                              'options': ['Pressure-wash aircraft electrical bays weekly',
                                          'Immediately clean and vacuum metallic swarf, drill '
                                          'clippings, and debris from wiring raceways as work '
                                          'proceeds',
                                          'Only clean wiring during major D-checks',
                                          'Use solvent on all exposed connectors'],
                              'order': 3,
                              'text': 'What does the EWIS maintenance philosophy "Clean as you go" '
                                      'mandate?'},
                             {'correct_option': 0,
                              'explanation': 'Pinching wires under clamp mounting tabs cuts into '
                                             'the insulation jacket and causes short circuits.',
                              'options': ['Pinching wires under the mounting screw or severely '
                                          'crushing the rubber cushion',
                                          'Using self-locking aircraft hardware',
                                          'Installing clamps on structural ribs with standoffs',
                                          'Ensuring bundle does not slide under light hand '
                                          'pressure'],
                              'order': 4,
                              'text': 'Which condition constitutes a hazardous clamp '
                                      'installation?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: EWIS Inspection Standards'}],
  'subject_code': 'EASA-EWIS-TG'},
 {'quizzes': [{'description': 'Test turbofan spool mechanics, active clearance control, and fuel '
                              'metering valves.',
               'passing_score': 75,
               'question_count': 3,
               'questions': [{'correct_option': 1,
                              'explanation': 'The N1 Low Pressure spool consists of the front fan '
                                             'and booster stages powered by the 4-stage low '
                                             'pressure turbine.',
                              'options': ['The High Pressure (N2) spool',
                                          'The Low Pressure (N1) spool driven by the LP turbine',
                                          'The accessory gearbox directly',
                                          'An auxiliary starter turbine'],
                              'order': 1,
                              'text': 'The CFM 56-5B is a dual-spool turbofan engine. Which rotor '
                                      'spool drives the front fan and booster stages?'},
                             {'correct_option': 1,
                              'explanation': 'Dual independent channels provide fail-safe '
                                             'redundancy and continuous engine health monitoring.',
                              'options': ['It has one active channel and switches to '
                                          'hydromechanical governor backup',
                                          'It features two independent channels (A & B), with '
                                          'automatic seamless switchover if the active channel '
                                          'degrades',
                                          'It uses manual flight deck pushrods',
                                          'It alternates channels based on aircraft altitude'],
                              'order': 2,
                              'text': 'How does the CFM 56-5B Electronic Control Unit (ECU) '
                                      'achieve channel redundancy?'},
                             {'correct_option': 1,
                              'explanation': 'Modulated fan and core air matches casing thermal '
                                             'contraction to rotor expansion, minimizing tip '
                                             'leakage.',
                              'options': ['To heat the cabin air',
                                          'To optimize turbine blade-tip clearances by blowing '
                                          'cooling air on the casing, maximizing fuel efficiency',
                                          'To lubricate main engine bearings',
                                          'To extinguish engine nacelle fires'],
                              'order': 3,
                              'text': 'What is the primary function of the Active Clearance '
                                      'Control (ACC) system?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Engine Architecture & FADEC Logic'}],
  'subject_code': 'CFM-56-FAM'},
 {'quizzes': [{'description': 'Verify understanding of steering bypass pin insertion, shear pins, '
                              'and ramp clearance.',
               'passing_score': 75,
               'question_count': 3,
               'questions': [{'correct_option': 1,
                              'explanation': 'The steering bypass pin routes hydraulic fluid back '
                                             'to the return line, allowing the nose gear to swivel '
                                             'freely.',
                              'options': ['Depressurize all aircraft cabin doors',
                                          'Insert the nose gear steering bypass pin to prevent '
                                          'hydraulic lockup of the steering cylinders',
                                          'Turn off all aircraft emergency lights',
                                          'Deflate the nose gear shock strut'],
                              'order': 1,
                              'text': 'What critical action must be completed before attaching a '
                                      'tow-bar to an aircraft nose landing gear?'},
                             {'correct_option': 1,
                              'explanation': 'Wing-walkers maintain visual clearance around '
                                             'wingtip extremities to prevent ground collisions.',
                              'options': ['To assist passengers with hand luggage',
                                          'To continuously monitor wingtip clearance from '
                                          'obstacles and immediately signal emergency stop to the '
                                          'tug driver if threatened',
                                          'To refuel the wing tanks while rolling',
                                          'To measure tire pressures during movement'],
                              'order': 2,
                              'text': 'What is the primary responsibility of a wing-walker during '
                                      'aircraft pushback in congested ramp areas?'},
                             {'correct_option': 1,
                              'explanation': 'Strong winds create dangerous lateral loads that can '
                                             'cause the airframe to slip off tripod jacks.',
                              'options': ['Jacking is prohibited on sunny days',
                                          'Ambient wind velocity must not exceed the maximum limit '
                                          'specified in the Aircraft Maintenance Manual (AMM)',
                                          'Jacking is only permitted during night shifts',
                                          'Temperature must be exactly 20 degrees Celsius'],
                              'order': 3,
                              'text': 'When jacking an aircraft, what is the primary ambient '
                                      'environmental limitation?'}],
               'time_limit_minutes': 10,
               'title': 'Quiz 1: Ramp Operations & Towing Safety'}],
  'subject_code': 'AIR-HD-OPS'},
 {'quizzes': [{'description': 'Assess knowledge on objective MCQ authoring, feedback delivery, and '
                              'Part-147 instructional standards.',
               'passing_score': 75,
               'question_count': 3,
               'questions': [{'correct_option': 1,
                              'explanation': 'Adult learners in technical trades require context, '
                                             'autonomy, and direct applicability to their '
                                             'maintenance tasks.',
                              'options': ['Learning is teacher-centered and passive',
                                          'Instruction is immediately relevant to their practical '
                                          'real-world duties and problem-centered',
                                          'Assessments consist entirely of memorization without '
                                          'context',
                                          'They are not permitted to ask questions'],
                              'order': 1,
                              'text': 'According to Knowles adult learning theory (Andragogy), '
                                      'adult learners are most motivated when:'},
                             {'correct_option': 1,
                              'explanation': 'Effective distractors must be plausible to '
                                             'unknowledgeable candidates while clearly incorrect '
                                             'to competent engineers.',
                              'options': ['Obviously humorous and absurd',
                                          'Plausible, based on common misconceptions or typical '
                                          'maintenance errors, and mutually exclusive',
                                          'Copied directly from medical textbooks',
                                          'True statements under all conditions'],
                              'order': 2,
                              'text': 'When authoring multiple-choice questions for EASA Part-66 '
                                      'basic knowledge examinations, the distractors (incorrect '
                                      'options) must be:'},
                             {'correct_option': 0,
                              'explanation': 'Part-147.A.105 mandates regular continuation '
                                             'training in instructional and technical skills every '
                                             '2 years.',
                              'options': ['At least every 24 months',
                                          'Every 10 years',
                                          'Only upon retirement',
                                          'Once during initial induction'],
                              'order': 3,
                              'text': 'Under EASA Part-147 requirements, how often must '
                                      'instructional staff update their industry technical '
                                      'knowledge and pedagogical competence?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Pedagogical Techniques & Examination Design'}],
  'subject_code': 'EASA-TTT-147'},
 {'quizzes': [{'description': 'Test arithmetic, fractions, decimals, binary numbers, and ratios.',
               'passing_score': 75,
               'question_count': 4,
               'questions': [{'correct_option': 1,
                              'explanation': '3/4 + 2/4 = 5/4. Then (5/4) * 8 = 40/4 = 10.',
                              'options': ['8', '10', '12', '14'],
                              'order': 1,
                              'text': 'Evaluate the expression: (3/4 + 1/2) * 8'},
                             {'correct_option': 2,
                              'explanation': '32 + 8 + 4 + 1 = 45.',
                              'options': ['35', '41', '45', '49'],
                              'order': 2,
                              'text': 'Convert the binary number 101101 to decimal equivalent:'},
                             {'correct_option': 1,
                              'explanation': '2x = 16 => x = 8.',
                              'options': ['6', '8', '7', '10'],
                              'order': 3,
                              'text': 'What is the value of x in the equation: 4x - 7 = 2x + 9?'},
                             {'correct_option': 1,
                              'explanation': '480 / 40 * 60 = 720 kg/hr.',
                              'options': ['640 kg/hr', '720 kg/hr', '800 kg/hr', '960 kg/hr'],
                              'order': 4,
                              'text': 'An aircraft consumes 480 kg of fuel in 40 minutes. What is '
                                      'its hourly fuel burn rate?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Mathematics Fundamentals'}],
  'subject_code': 'PART66-M01'},
 {'quizzes': [{'description': 'Newtonian mechanics, friction, Pascal law, and heat transfer.',
               'passing_score': 75,
               'question_count': 3,
               'questions': [{'correct_option': 0,
                              'explanation': 'Total pressure = P_static + 1/2 * rho * V².',
                              'options': ['Dynamic pressure + Static pressure = Total pressure',
                                          'Static pressure increases when velocity increases',
                                          'Density increases with airspeed',
                                          'Pressure is independent of speed'],
                              'order': 1,
                              'text': 'According to Bernoulli’s theorem for incompressible fluid '
                                      'flow:'},
                             {'correct_option': 1,
                              'explanation': '100 / 5 = 20.',
                              'options': ['10', '20', '50', '500'],
                              'order': 2,
                              'text': 'What is the mechanical advantage of a hydraulic press with '
                                      'input area 5 cm² and output area 100 cm²?'},
                             {'correct_option': 1,
                              'explanation': 'Transverse particles oscillate at 90 degrees to wave '
                                             'travel direction.',
                              'options': ['Parallel to propagation',
                                          'Perpendicular to wave propagation',
                                          'Opposite to wave velocity',
                                          'Rotational only'],
                              'order': 3,
                              'text': 'In transverse wave motion, particle oscillation is:'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Statics, Dynamics & Thermodynamics'}],
  'subject_code': 'PART66-M02'},
 {'quizzes': [{'description': 'Test circuit analysis, resistance combinations, and magnetic flux '
                              'density.',
               'passing_score': 75,
               'question_count': 3,
               'questions': [{'correct_option': 1,
                              'explanation': 'R_total = 60 ohms. I = 120 / 60 = 2 A.',
                              'options': ['1 A', '2 A', '3 A', '4 A'],
                              'order': 1,
                              'text': 'Three resistors of 10, 20, and 30 ohms are connected in '
                                      'series across 120V DC. What is the total current?'},
                             {'correct_option': 2,
                              'explanation': 'Xc = 1 / (2 * pi * f * C). As f increases, Xc '
                                             'decreases.',
                              'options': ['It increases linearly',
                                          'It remains unchanged',
                                          'It decreases inversely',
                                          'It drops to zero instantly'],
                              'order': 2,
                              'text': 'What happens to capacitive reactance (Xc) when AC frequency '
                                      'increases?'},
                             {'correct_option': 1,
                              'explanation': 'A lead-acid cell delivers approximately 2.0 to 2.1 '
                                             'Volts nominal.',
                              'options': ['1.2 Volts', '2.0 Volts', '3.7 Volts', '12 Volts'],
                              'order': 3,
                              'text': 'In an aircraft lead-acid battery, what is the nominal '
                                      'voltage of each single cell?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: DC Circuits & Magnetism'}],
  'subject_code': 'PART66-M03'},
 {'quizzes': [{'description': 'Covers PN junctions, rectification, BJT biasing, and op-amps.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'Silicon requires approximately 0.7V forward bias to '
                                             'conduct.',
                              'options': ['0.2 Volts', '0.7 Volts', '1.5 Volts', '3.3 Volts'],
                              'order': 1,
                              'text': 'What is the barrier potential of a forward-biased silicon '
                                      'PN junction diode at room temperature?'},
                             {'correct_option': 1,
                              'explanation': 'Ideal op-amps have infinite input impedance and zero '
                                             'output impedance.',
                              'options': ['Zero input impedance',
                                          'Infinite input impedance and zero output impedance',
                                          'Unity gain at DC',
                                          'Zero bandwidth'],
                              'order': 2,
                              'text': 'An ideal operational amplifier (Op-Amp) is characterized '
                                      'by:'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Diodes & Transistor Amplifiers'}],
  'subject_code': 'PART66-M04'},
 {'quizzes': [{'description': 'Test digital bus standards, logic gates, and ESD protective '
                              'handling.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 2,
                              'explanation': 'The ARINC 429 standard utilizes a 32-bit word '
                                             'format.',
                              'options': ['16 bits', '24 bits', '32 bits', '64 bits'],
                              'order': 1,
                              'text': 'An ARINC 429 data bus transmission word consists of how '
                                      'many total bits?'},
                             {'correct_option': 2,
                              'explanation': 'An AND gate produces 1 only when all inputs are 1.',
                              'options': ['OR gate', 'NAND gate', 'AND gate', 'XOR gate'],
                              'order': 2,
                              'text': 'Which logic gate outputs a binary 1 ONLY when all its '
                                      'inputs are 1?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: ARINC 429 & Logic Architecture'}],
  'subject_code': 'PART66-M05'},
 {'quizzes': [{'description': 'Assess AN/MS bolts, corrosion types, and composite matrix.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'The raised cross indicates standard aircraft-grade '
                                             'alloy steel.',
                              'options': ['Carriage bolt',
                                          'Standard AN alloy steel aircraft bolt',
                                          'Left-hand thread bolt',
                                          'Titanium bolt'],
                              'order': 1,
                              'text': 'An aircraft bolt marked with a raised cross on its head is '
                                      'classified as:'},
                             {'correct_option': 1,
                              'explanation': 'Galvanic corrosion attacks the more anodic metal.',
                              'options': ['Stress corrosion',
                                          'Galvanic corrosion',
                                          'Intergranular corrosion',
                                          'Fretting corrosion'],
                              'order': 2,
                              'text': 'What type of corrosion occurs between two dissimilar metals '
                                      'in electrical contact in an electrolyte?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Metallurgy & Fasteners'}],
  'subject_code': 'PART66-M06'},
 {'quizzes': [{'description': 'Safety wiring, torque calculation, and NDT inspection.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'AC 43.13-1B mandates 6 to 8 twists per inch.',
                              'options': ['2 to 4 twists per inch',
                                          '6 to 8 twists per inch',
                                          '12 to 16 twists per inch',
                                          '25 twists per inch'],
                              'order': 1,
                              'text': 'When locking fasteners with double-twist safety wire, what '
                                      'is the recommended twist rate?'},
                             {'correct_option': 2,
                              'explanation': 'Magnetic particle inspection requires ferromagnetic '
                                             'material.',
                              'options': ['Liquid penetrant',
                                          'Eddy current',
                                          'Magnetic particle inspection',
                                          'Ultrasonic'],
                              'order': 2,
                              'text': 'Which Non-Destructive Testing (NDT) method is suitable ONLY '
                                      'for ferromagnetic materials?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Workshop Tooling & Locking'}],
  'subject_code': 'PART66-M07'},
 {'quizzes': [{'description': 'Test angle of attack, induced drag, and aspect ratio.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'High aspect ratio wings reduce induced drag by '
                                             'weakening tip vortices.',
                              'options': ['Increases induced drag',
                                          'Reduces induced drag',
                                          'Has zero effect',
                                          'Eliminates parasitic drag'],
                              'order': 1,
                              'text': 'How does increasing the aspect ratio of an aircraft wing '
                                      'affect induced drag?'},
                             {'correct_option': 1,
                              'explanation': 'A stall occurs when the critical angle of attack is '
                                             'exceeded.',
                              'options': ['Excessive airspeed',
                                          'Exceeding the critical angle of attack',
                                          'Low fuel',
                                          'Flap extension'],
                              'order': 2,
                              'text': 'What causes an aircraft wing to stall?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Lift, Drag & Stability'}],
  'subject_code': 'PART66-M08'},
 {'quizzes': [{'description': 'Covers visual acuity, noise limits, and error taxonomy.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'Safety directives mandate hearing protection at or '
                                             'above 85 dBA.',
                              'options': ['60 dBA', '85 dBA', '120 dBA', '150 dBA'],
                              'order': 1,
                              'text': 'At what continuous hangar noise level is hearing protection '
                                      'legally mandatory?'},
                             {'correct_option': 1,
                              'explanation': 'Commission means doing something wrong; omission is '
                                             'skipping a required action.',
                              'options': ['Omits a required step',
                                          'Performs an action incorrectly or carries out the wrong '
                                          'task',
                                          'Reports a defect',
                                          'Signs off a completed card'],
                              'order': 2,
                              'text': 'An error of commission occurs when a technician:'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Psychological & Ergonomic Factors'}],
  'subject_code': 'PART66-M09'},
 {'quizzes': [{'description': 'Certificate of Release to Service (CRS), Part-145 approvals, and '
                              'Part-66 categories.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'Under Part-145.A.50, a Certificate of Release to '
                                             'Service (CRS) is mandatory.',
                              'options': ['Airworthiness Certificate Form 15',
                                          'Certificate of Release to Service (CRS)',
                                          'Export Permit',
                                          'Annex 6 Note'],
                              'order': 1,
                              'text': 'What document is issued by an EASA Part-145 organisation to '
                                      'release an aircraft to service after maintenance?'},
                             {'correct_option': 1,
                              'explanation': 'EASA 66.A.15 requires an applicant to be at least 21 '
                                             'years of age.',
                              'options': ['18 years', '21 years', '25 years', 'No minimum age'],
                              'order': 2,
                              'text': 'What is the minimum age to be issued an EASA Part-66 '
                                      'Aircraft Maintenance Licence?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: EASA Regulations & Licensing'}],
  'subject_code': 'PART66-M10'},
 {'quizzes': [{'description': 'Test hydraulics, pressurization, and primary flight controls.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'Cabin pressure is controlled by varying outflow '
                                             'valve openings while inflow remains steady.',
                              'options': ['Engine throttle levers',
                                          'Outflow valves',
                                          'Air conditioning pack intake doors',
                                          'Oxygen mask deployment'],
                              'order': 1,
                              'text': 'In commercial transport aircraft, cabin altitude is '
                                      'primarily regulated by modulating:'},
                             {'correct_option': 1,
                              'explanation': 'Fusible plugs melt under extreme brake heat to '
                                             'release tire pressure safely.',
                              'options': ['To inflate the tire',
                                          'To safely deflate the tire before excessive brake heat '
                                          'causes an explosive burst',
                                          'To ground static electricity',
                                          'To balance the wheel'],
                              'order': 2,
                              'text': 'What is the purpose of a fuse plug (thermal plug) in an '
                                      'aircraft wheel assembly?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Aeroplane Systems & Airframes'}],
  'subject_code': 'PART66-M11'},
 {'quizzes': [{'description': 'Test swashplate mechanics, gyroscopic precession, and autorotation.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'The advancing blade flaps upward, reducing its '
                                             'effective angle of attack to equalize lift across '
                                             'the rotor disc.',
                              'options': ['By increasing engine RPM',
                                          'By blade flapping and lead-lag hinges',
                                          'By locking the collective lever',
                                          'By deploying tail fins'],
                              'order': 1,
                              'text': 'How is dissymmetry of lift compensated for in a semi-rigid '
                                      'or fully articulated helicopter rotor system?'},
                             {'correct_option': 1,
                              'explanation': 'Potential energy of descent creates an upward '
                                             'airflow driving the rotor in autorotation.',
                              'options': ['An auxiliary electric motor',
                                          'Upward airflow through the rotor disc as the helicopter '
                                          'descends',
                                          'Residual tail rotor torque',
                                          'Battery power'],
                              'order': 2,
                              'text': 'During helicopter autorotation following an engine failure, '
                                      'what drives the main rotor?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Rotary Aerodynamics & Rotors'}],
  'subject_code': 'PART66-M12'},
 {'quizzes': [{'description': 'Test TCAS resolution advisories, ILS modulation, and Inertial '
                              'Reference Systems.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'The localizer operates in VHF (108.10-111.95 MHz) to '
                                             'provide lateral runway alignment.',
                              'options': ['Vertical glidepath guidance',
                                          'Horizontal lateral runway centerline guidance',
                                          'Distance to touchdown in nautical miles',
                                          'Windshear detection'],
                              'order': 1,
                              'text': 'In an Instrument Landing System (ILS), the localizer '
                                      'transmitter provides:'},
                             {'correct_option': 0,
                              'explanation': 'TCAS II issues vertical climb or descend maneuvers '
                                             'to prevent mid-air collisions.',
                              'options': ['Execute immediate vertical evasive maneuvers (climb or '
                                          'descend)',
                                          'Turn left or right 45 degrees',
                                          'Shut down engines',
                                          'Report to ATC immediately'],
                              'order': 2,
                              'text': 'What does a TCAS II Resolution Advisory (RA) command the '
                                      'flight crew to do?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Navigation & Auto-Flight Guidance'}],
  'subject_code': 'PART66-M13'},
 {'quizzes': [{'description': 'Test PMA dedicated alternators, thermocouple probes, and EGT '
                              'instrumentation.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'A dedicated PMA ensures FADEC power is completely '
                                             'independent of aircraft electrical bus failures.',
                              'options': ['Aircraft main battery only',
                                          'An engine-driven Permanent Magnet Alternator (PMA)',
                                          'APU generator only',
                                          'Solar panels on nacelles'],
                              'order': 1,
                              'text': 'What provides dedicated electrical power to the engine '
                                      'FADEC Electronic Control Unit once the engine is rotating?'},
                             {'correct_option': 1,
                              'explanation': 'Chromel-Alumel thermocouples generate voltage '
                                             'directly proportional to high turbine exhaust '
                                             'temperatures.',
                              'options': ['Potentiometers',
                                          'Chromel-Alumel (Type K) thermocouples',
                                          'Thermistor beads',
                                          'Optical infrared cameras'],
                              'order': 2,
                              'text': 'Exhaust Gas Temperature (EGT) is typically measured using '
                                      'which type of sensor?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Engine Electronic Controls'}],
  'subject_code': 'PART66-M14'},
 {'quizzes': [{'description': 'Brayton cycle, compressor surge margins, and turbine blade cooling.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 2,
                              'explanation': 'Gas turbines operate on the continuous Brayton '
                                             'cycle: compression, constant-pressure combustion, '
                                             'and expansion.',
                              'options': ['Otto cycle',
                                          'Diesel cycle',
                                          'Brayton (Joule) cycle',
                                          'Carnot cycle'],
                              'order': 1,
                              'text': 'The ideal thermodynamic cycle on which gas turbine engines '
                                      'operate is known as the:'},
                             {'correct_option': 1,
                              'explanation': 'Compressor bleed air routed through hollow internal '
                                             'passages forms an insulating thermal barrier film.',
                              'options': ['Painting with heat-resistant enamel',
                                          'Internal convection cooling air and external film '
                                          'cooling holes',
                                          'Spraying with fuel',
                                          'Operating only at high altitude'],
                              'order': 2,
                              'text': 'High-pressure turbine blades are protected from gas '
                                      'temperatures exceeding metal melting points primarily by:'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Thermodynamic Cycles & Compressors'}],
  'subject_code': 'PART66-M15'},
 {'quizzes': [{'description': 'Test Otto 4-stroke cycle, magneto ignition, and detonation vs '
                              'pre-ignition.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'Dual magnetos provide safety redundancy if one fails '
                                             'and improve combustion speed across two spark plugs.',
                              'options': ['To increase fuel burn',
                                          'For redundancy and more efficient dual-flame front '
                                          'combustion',
                                          'To charge dual batteries',
                                          'To power cabin heating'],
                              'order': 1,
                              'text': 'Why do certified aircraft piston engines utilize two '
                                      'completely independent magnetos?'},
                             {'correct_option': 1,
                              'explanation': 'Detonation produces severe pressure spikes that '
                                             'damage pistons and cylinder heads.',
                              'options': ['Controlled slow burning of fuel',
                                          'Extremely rapid uncontrolled explosive combustion of '
                                          'unburned end-gas causing severe cylinder damage',
                                          'Failure of the starter motor',
                                          'Exhaust backfiring on descent'],
                              'order': 2,
                              'text': 'Detonation in an aircraft reciprocating piston engine is '
                                      'characterized by:'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Reciprocating Engine Mechanics'}],
  'subject_code': 'PART66-M16'},
 {'quizzes': [{'description': 'Test aerodynamic twisting moments, feathering latch pins, and '
                              'synchrophasers.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'Feathering aligns blades with the relative wind, '
                                             'averting severe drag and preserving single-engine '
                                             'flight performance.',
                              'options': ['To reverse aircraft direction',
                                          'To rotate blade chord parallel to airflow, eliminating '
                                          'windmill rotation and drastically reducing aerodynamic '
                                          'drag',
                                          'To restart the engine automatically',
                                          'To recharge the primary batteries'],
                              'order': 1,
                              'text': 'What is the primary purpose of feathering a propeller '
                                      'following an in-flight engine failure on a multi-engine '
                                      'aircraft?'},
                             {'correct_option': 1,
                              'explanation': 'Centrifugal force acting on blade mass distribution '
                                             'naturally forces blades toward fine (flat) pitch.',
                              'options': ['A higher pitch angle',
                                          'A lower pitch (fine) angle',
                                          'Feathered pitch',
                                          'Reverse pitch'],
                              'order': 2,
                              'text': 'Centrifugal twisting moment on a rotating propeller blade '
                                      'tends to turn the blade toward:'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Constant-Speed Governors & Feathering'}],
  'subject_code': 'PART66-M17'},
 {'quizzes': [{'description': 'Test high-voltage DC buses, inverter modulation, and thermal '
                              'runaway prevention.',
               'passing_score': 75,
               'question_count': 2,
               'questions': [{'correct_option': 1,
                              'explanation': 'HVIL is a critical safety circuit that cuts '
                                             'high-voltage contactor power if a harness is '
                                             'disconnected.',
                              'options': ['To increase battery charging speed',
                                          'To continuously verify the physical and electrical '
                                          'integrity of all high-voltage connectors and '
                                          'de-energize contactors instantly if any plug opens',
                                          'To cool electric motor windings',
                                          'To synchronize navigation lights'],
                              'order': 1,
                              'text': 'What is the primary function of a High Voltage Interlock '
                                      'Loop (HVIL) in an electric aircraft propulsion system?'},
                             {'correct_option': 1,
                              'explanation': 'PMSM motors deliver the highest torque-to-weight '
                                             'ratio and efficiency required for aeronautical '
                                             'propulsion.',
                              'options': ['Brushed DC motor with mechanical commutator',
                                          'Permanent Magnet Synchronous Motor (PMSM) / Brushless '
                                          'DC',
                                          'Single-phase AC shaded-pole motor',
                                          'Stepper motor'],
                              'order': 2,
                              'text': 'Which type of electric motor is predominantly used for '
                                      'electric aircraft propulsion due to its high power density '
                                      'and efficiency?'}],
               'time_limit_minutes': 15,
               'title': 'Quiz 1: Electric Motors & High-Voltage Architecture'}],
  'subject_code': 'PART66-M18'}]


class Command(BaseCommand):
    help = (
        "Seed assessments database with 24 official EASA quizzes and 62 multiple-choice "
        "question bank items across all 6 Part-145 courses and 18 Part-66 modules."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Clear existing quizzes and question bank items before seeding.",
        )

    def handle(self, *args, **options):
        clear = options.get("clear", False)
        required_codes = {entry["subject_code"] for entry in ASSESSMENTS_SEED_DATA}

        with transaction.atomic():
            existing_codes = set(
                Subject.objects.filter(code__in=required_codes).values_list("code", flat=True)
            )
            if len(existing_codes) < len(required_codes):
                call_command("seed_curriculum", stdout=self.stdout)

            if clear:
                Question.objects.all().delete()
                Quiz.objects.all().delete()
                self.stdout.write(self.style.WARNING("Cleared existing assessment quizzes and questions."))

            subjects_by_code = {
                subj.code: subj
                for subj in Subject.objects.filter(code__in=required_codes)
            }

            quizzes_created = 0
            quizzes_updated = 0
            questions_created = 0
            questions_updated = 0

            for entry in ASSESSMENTS_SEED_DATA:
                subject = subjects_by_code[entry["subject_code"]]
                for quiz_data in entry.get("quizzes", []):
                    quiz_defaults = {
                        "description": quiz_data.get("description", ""),
                        "time_limit_minutes": int(quiz_data.get("time_limit_minutes", 15)),
                        "passing_score": int(quiz_data.get("passing_score", 75)),
                        "question_count": int(quiz_data.get("question_count", 5)),
                        "is_active": True,
                    }
                    quiz, qz_created = Quiz.objects.update_or_create(
                        subject=subject,
                        title=quiz_data["title"],
                        defaults=quiz_defaults,
                    )
                    if qz_created:
                        quizzes_created += 1
                    else:
                        quizzes_updated += 1

                    for idx, q_data in enumerate(quiz_data.get("questions", []), start=1):
                        q_defaults = {
                            "options": list(q_data["options"]),
                            "correct_option": int(q_data["correct_option"]),
                            "explanation": q_data.get("explanation", ""),
                            "order": int(q_data.get("order", idx)),
                            "is_active": True,
                        }
                        _, q_created = Question.objects.update_or_create(
                            quiz=quiz,
                            text=q_data["text"],
                            defaults=q_defaults,
                        )
                        if q_created:
                            questions_created += 1
                        else:
                            questions_updated += 1

            self.stdout.write(
                self.style.SUCCESS(
                    f"Successfully seeded assessments: {quizzes_created + quizzes_updated} quizzes "
                    f"({quizzes_created} created, {quizzes_updated} updated) and "
                    f"{questions_created + questions_updated} questions "
                    f"({questions_created} created, {questions_updated} updated)."
                )
            )
