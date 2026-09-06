---- MODULE InvocationAuthority ----
EXTENDS Naturals

(***************************************************************************)
(* A small finite model of one asynchronous request identity j. It         *)
(* explores the complete reachable state graph of this abstraction, rather *)
(* than all implementation states or possible host policies.               *)
(***************************************************************************)

CONSTANTS UseEntryEpoch,
          UseGeneration,
          UseContext,
          UseMonotonicContext,
          AllowEarlyContextChange,
          UseLifecycleChecks,
          UseDispatchRevalidation,
          UseTerminalLatch,
          UseConsumeLatch

RequestStates == {"idle", "issued", "admitted", "rejected", "dispatched", "indeterminate"}
TokenValues == {0, 1}
ContextRevisions == 0..2
CompletionClaimValues == 0..2
AcceptedCommandValues == 0..2
RejectedSubmissionValues == 0..1
IndeterminateSubmissionValues == 0..1

ToggleToken(token) == 1 - token

VARIABLES requestState,
          ownerActive,
          currentEpoch,
          currentGeneration,
          currentContext,
          currentContextRevision,
          capturedEpoch,
          capturedGeneration,
          capturedContext,
          capturedContextRevision,
          deadlineOpen,
          cancelled,
          resultReady,
          completionClaims,
          admitted,
          consumed,
          acceptedCommands,
          rejectedSubmissions,
          indeterminateSubmissions,
          badAdmission,
          badDispatch

vars == <<requestState,
          ownerActive,
          currentEpoch,
          currentGeneration,
          currentContext,
          currentContextRevision,
          capturedEpoch,
          capturedGeneration,
          capturedContext,
          capturedContextRevision,
          deadlineOpen,
          cancelled,
          resultReady,
          completionClaims,
          admitted,
          consumed,
          acceptedCommands,
          rejectedSubmissions,
          indeterminateSubmissions,
          badAdmission,
          badDispatch>>

Init ==
  /\ requestState = "idle"
  /\ ownerActive = TRUE
  /\ currentEpoch = 0
  /\ currentGeneration = 0
  /\ currentContext = 0
  /\ currentContextRevision = 0
  /\ capturedEpoch = 0
  /\ capturedGeneration = 0
  /\ capturedContext = 0
  /\ capturedContextRevision = 0
  /\ deadlineOpen = TRUE
  /\ cancelled = FALSE
  /\ resultReady = FALSE
  /\ completionClaims = 0
  /\ admitted = FALSE
  /\ consumed = FALSE
  /\ acceptedCommands = 0
  /\ rejectedSubmissions = 0
  /\ indeterminateSubmissions = 0
  /\ badAdmission = FALSE
  /\ badDispatch = FALSE

(* The semantic context may return to A; its host-published revision does not. *)
ContextMatches ==
  IF UseMonotonicContext
    THEN currentContextRevision = capturedContextRevision
    ELSE currentContext = capturedContext

SubmissionAttempts == acceptedCommands + rejectedSubmissions + indeterminateSubmissions

FullAuthority ==
  /\ ownerActive
  /\ ~cancelled
  /\ deadlineOpen
  /\ (IF UseEntryEpoch THEN currentEpoch = capturedEpoch ELSE TRUE)
  /\ (IF UseGeneration THEN currentGeneration = capturedGeneration ELSE TRUE)
  /\ (IF UseContext THEN ContextMatches ELSE TRUE)

ContractAuthority ==
  /\ ownerActive
  /\ ~cancelled
  /\ deadlineOpen
  /\ currentEpoch = capturedEpoch
  /\ currentGeneration = capturedGeneration
  /\ currentContextRevision = capturedContextRevision

AdmissionGate ==
  /\ resultReady
  /\ (IF UseTerminalLatch THEN requestState = "issued" ELSE TRUE)
  /\ (IF UseEntryEpoch THEN currentEpoch = capturedEpoch ELSE TRUE)
  /\ (IF UseGeneration THEN currentGeneration = capturedGeneration ELSE TRUE)
  /\ (IF UseContext THEN ContextMatches ELSE TRUE)
  /\ (IF UseLifecycleChecks
        THEN ownerActive /\ ~cancelled /\ deadlineOpen
        ELSE deadlineOpen)

DispatchGate ==
  /\ admitted
  /\ (IF UseConsumeLatch
        THEN acceptedCommands = 0 /\ indeterminateSubmissions = 0
        ELSE TRUE)
  /\ (IF UseDispatchRevalidation THEN FullAuthority ELSE TRUE)

Start ==
  /\ requestState = "idle"
  /\ requestState' = "issued"
  /\ capturedEpoch' = currentEpoch
  /\ capturedGeneration' = currentGeneration
  /\ capturedContext' = currentContext
  /\ capturedContextRevision' = currentContextRevision
  /\ UNCHANGED <<ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, deadlineOpen,
                  cancelled, resultReady, completionClaims, admitted,
                  consumed, acceptedCommands, rejectedSubmissions,
                  indeterminateSubmissions,
                  badAdmission, badDispatch>>

BranchExit ==
  /\ requestState \in {"issued", "admitted"}
  /\ ownerActive
  /\ currentEpoch = capturedEpoch
  /\ ownerActive' = FALSE
  /\ UNCHANGED <<requestState, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled,
                  resultReady, completionClaims, admitted, consumed,
                  acceptedCommands, rejectedSubmissions, indeterminateSubmissions, badAdmission,
                  badDispatch>>

Reenter ==
  /\ ~ownerActive
  /\ currentEpoch = capturedEpoch
  /\ ownerActive' = TRUE
  /\ currentEpoch' = ToggleToken(currentEpoch)
  /\ requestState' = "issued"
  /\ UNCHANGED <<currentGeneration, currentContext, currentContextRevision,
                  capturedEpoch, capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled,
                  resultReady, completionClaims, admitted, consumed,
                  acceptedCommands, rejectedSubmissions, indeterminateSubmissions, badAdmission,
                  badDispatch>>

Supersede ==
  /\ requestState \in {"issued", "admitted"}
  /\ currentGeneration = capturedGeneration
  /\ currentGeneration' = ToggleToken(currentGeneration)
  /\ UNCHANGED <<requestState, ownerActive, currentEpoch, currentContext,
                  currentContextRevision, capturedEpoch, capturedGeneration,
                  capturedContext, capturedContextRevision, deadlineOpen,
                  cancelled, resultReady, completionClaims, admitted,
                  consumed, acceptedCommands, rejectedSubmissions,
                  indeterminateSubmissions,
                  badAdmission, badDispatch>>

(* These are newly published observations: A -> B -> A, revisions 0 -> 1 -> 2. *)
ContextChange ==
  /\ (IF AllowEarlyContextChange THEN TRUE ELSE requestState = "admitted")
  /\ requestState \in {"issued", "admitted"}
  /\ currentContextRevision = 0
  /\ currentContext' = 1
  /\ currentContextRevision' = 1
  /\ UNCHANGED <<requestState, ownerActive, currentEpoch, currentGeneration,
                  capturedEpoch, capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled,
                  resultReady, completionClaims, admitted, consumed,
                  acceptedCommands, rejectedSubmissions, indeterminateSubmissions, badAdmission,
                  badDispatch>>

ContextReturn ==
  /\ (IF AllowEarlyContextChange THEN TRUE ELSE requestState = "admitted")
  /\ requestState \in {"issued", "admitted"}
  /\ currentContextRevision = 1
  /\ currentContext' = 0
  /\ currentContextRevision' = 2
  /\ UNCHANGED <<requestState, ownerActive, currentEpoch, currentGeneration,
                  capturedEpoch, capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled,
                  resultReady, completionClaims, admitted, consumed,
                  acceptedCommands, rejectedSubmissions, indeterminateSubmissions, badAdmission,
                  badDispatch>>

Timeout ==
  /\ requestState \in {"issued", "admitted"}
  /\ deadlineOpen
  /\ deadlineOpen' = FALSE
  /\ UNCHANGED <<requestState, ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, cancelled, resultReady,
                  completionClaims, admitted, consumed, acceptedCommands,
                  rejectedSubmissions, indeterminateSubmissions, badAdmission, badDispatch>>

Cancel ==
  /\ requestState \in {"issued", "admitted"}
  /\ ~cancelled
  /\ cancelled' = TRUE
  /\ UNCHANGED <<requestState, ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, resultReady,
                  completionClaims, admitted, consumed, acceptedCommands,
                  rejectedSubmissions, indeterminateSubmissions, badAdmission, badDispatch>>

Complete ==
  /\ requestState = "issued"
  /\ ~resultReady
  /\ resultReady' = TRUE
  /\ completionClaims' = completionClaims + 1
  /\ UNCHANGED <<requestState, ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled, admitted,
                  consumed, acceptedCommands, rejectedSubmissions,
                  indeterminateSubmissions,
                  badAdmission, badDispatch>>

DuplicateComplete ==
  /\ requestState = "issued"
  /\ resultReady
  /\ (IF UseTerminalLatch THEN FALSE ELSE TRUE)
  /\ resultReady' = TRUE
  /\ completionClaims' = 2
  /\ UNCHANGED <<requestState, ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled, admitted,
                  consumed, acceptedCommands, rejectedSubmissions,
                  indeterminateSubmissions,
                  badAdmission, badDispatch>>

AdmitAccepted ==
  /\ requestState = "issued"
  /\ AdmissionGate
  /\ requestState' = "admitted"
  /\ admitted' = TRUE
  /\ badAdmission' = (badAdmission \/ ~ContractAuthority)
  /\ UNCHANGED <<ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled,
                  resultReady, completionClaims, consumed, acceptedCommands,
                  rejectedSubmissions, indeterminateSubmissions, badDispatch>>

AdmitRejected ==
  /\ requestState = "issued"
  /\ resultReady
  /\ requestState' = "rejected"
  /\ UNCHANGED <<ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled,
                  resultReady, completionClaims, admitted, consumed,
                  acceptedCommands, rejectedSubmissions, indeterminateSubmissions, badAdmission,
                  badDispatch>>

(***************************************************************************)
(* Each attempt is one serial owner operation. No publication, revocation, *)
(* or second dispatch interleaves with its final gate, synchronous host    *)
(* callback and accepted-command commit. Dispatch abstracts the authorised *)
(* handoff and its outcome; its linearisation point is the successful final*)
(* check and reservation at the start of the handoff. The serial operation *)
(* implicitly reserves j until return. External time/receipt and process   *)
(* crash/restart are outside this failure-free abstraction. Serialisation  *)
(* is an integration precondition, not a distributed transaction.         *)
(* A host rejection has no command effect and leaves j available for retry.*)
(* An indeterminate acknowledgement seals j without asserting acceptance.   *)
(***************************************************************************)
SubmitRejected ==
  /\ requestState = "admitted"
  /\ DispatchGate
  /\ rejectedSubmissions = 0
  /\ rejectedSubmissions' = 1
  /\ UNCHANGED <<requestState, ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled,
                  resultReady, completionClaims, admitted, consumed,
                  acceptedCommands, indeterminateSubmissions,
                  badAdmission, badDispatch>>

SubmitIndeterminate ==
  /\ requestState = "admitted"
  /\ DispatchGate
  /\ indeterminateSubmissions = 0
  /\ requestState' = "indeterminate"
  /\ indeterminateSubmissions' = 1
  /\ UNCHANGED <<ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled,
                  resultReady, completionClaims, admitted, consumed,
                  acceptedCommands, rejectedSubmissions, badAdmission,
                  badDispatch>>

Dispatch ==
  /\ (requestState = "admitted"
      \/ (~UseConsumeLatch /\ requestState = "dispatched"))
  /\ DispatchGate
  /\ acceptedCommands < 2
  /\ requestState' = "dispatched"
  /\ consumed' = TRUE
  /\ acceptedCommands' = acceptedCommands + 1
  /\ badDispatch' = (badDispatch \/ ~ContractAuthority)
  /\ UNCHANGED <<ownerActive, currentEpoch, currentGeneration,
                  currentContext, currentContextRevision, capturedEpoch,
                  capturedGeneration, capturedContext,
                  capturedContextRevision, deadlineOpen, cancelled,
                  resultReady, completionClaims, rejectedSubmissions,
                  indeterminateSubmissions,
                  admitted, badAdmission>>

NonContextNext ==
  \/ Start
  \/ BranchExit
  \/ Reenter
  \/ Supersede
  \/ Timeout
  \/ Cancel
  \/ Complete
  \/ DuplicateComplete
  \/ AdmitAccepted
  \/ AdmitRejected
  \/ SubmitRejected
  \/ SubmitIndeterminate
  \/ Dispatch

Next ==
  \/ NonContextNext
  \/ ContextChange
  \/ ContextReturn

TypeOK ==
  /\ requestState \in RequestStates
  /\ ownerActive \in BOOLEAN
  /\ currentEpoch \in TokenValues
  /\ currentGeneration \in TokenValues
  /\ currentContext \in TokenValues
  /\ currentContextRevision \in ContextRevisions
  /\ capturedEpoch \in TokenValues
  /\ capturedGeneration \in TokenValues
  /\ capturedContext \in TokenValues
  /\ capturedContextRevision \in ContextRevisions
  /\ deadlineOpen \in BOOLEAN
  /\ cancelled \in BOOLEAN
  /\ resultReady \in BOOLEAN
  /\ completionClaims \in CompletionClaimValues
  /\ admitted \in BOOLEAN
  /\ consumed \in BOOLEAN
  /\ acceptedCommands \in AcceptedCommandValues
  /\ rejectedSubmissions \in RejectedSubmissionValues
  /\ indeterminateSubmissions \in IndeterminateSubmissionValues
  /\ badAdmission \in BOOLEAN
  /\ badDispatch \in BOOLEAN

Safety ==
  /\ ~badAdmission
  /\ ~badDispatch
  /\ completionClaims <= 1
  /\ acceptedCommands <= 1
  /\ indeterminateSubmissions <= 1
  /\ acceptedCommands + indeterminateSubmissions <= 1
  /\ consumed = (acceptedCommands > 0)
  /\ (indeterminateSubmissions = 1 => requestState = "indeterminate")
  /\ (IF UseConsumeLatch THEN consumed => requestState = "dispatched" ELSE TRUE)

(* A reachability probe: the full contract permits rejection followed by acceptance. *)
NoAcceptedRetry == ~(rejectedSubmissions = 1 /\ acceptedCommands = 1)

(* A reachability probe: an uncertain acknowledgement is represented. *)
NoIndeterminateOutcome == ~(indeterminateSubmissions = 1)

====
