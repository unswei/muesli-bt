(defbt drive-or-hold
  (sel
    (seq (cond bb-has obstacle-clear)
         (act bb-put-int command 1))
    (act bb-put-int command 0)))

(define robot (bt.new-instance drive-or-hold))
(define observed '((obstacle-clear #t)))
(bt.tick robot observed)
(print (list 'command (bt.blackboard.get robot 'command -1)))
