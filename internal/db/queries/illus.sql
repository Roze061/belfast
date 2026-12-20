-- name: GetCommanderIllus :one
SELECT illus, illus_display FROM commanders WHERE id = ?;

-- name: SetCommanderIllus :exec
UPDATE commanders SET illus = ? WHERE id = ?;

-- name: SetCommanderIllusDisplay :exec
UPDATE commanders SET illus_display = ? WHERE id = ?;
