SELECT t1.tx_id AS left_id, t2.tx_id AS right_id
FROM v_transaction_hash t1
JOIN v_transaction_hash t2
  ON t1.hash = t2.hash
WHERE t1.tx_id <> t2.tx_id;
