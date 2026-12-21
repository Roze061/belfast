package game

import (
	"context"
	"encoding/json"
	"slices"
	"sync"

	"google.golang.org/protobuf/proto"

	"github.com/ggmolly/belfast/internal/connection"
	"github.com/ggmolly/belfast/internal/db"
	"github.com/ggmolly/belfast/internal/gamedata"
	"github.com/ggmolly/belfast/internal/logger"
	"github.com/ggmolly/belfast/internal/protobuf"
)

const (
	dropTypeSkinIllus  = 34
	chargeServiceGoods = 6
)

type skinIllusRow struct {
	PayID uint32 `json:"pay_id"`
}

type chargeGoodsRow struct {
	ExtraService     uint32          `json:"extra_service"`
	ExtraServiceItem json.RawMessage `json:"extra_service_item"`
}

var skinIllusConfigs = sync.OnceValues(func() (map[uint32]skinIllusRow, error) {
	var rows map[uint32]skinIllusRow
	on, err := gamedata.Feature(gamedata.Load("ship_skin_illustration", &rows))
	if err != nil {
		return nil, err
	}
	if !on {
		return map[uint32]skinIllusRow{}, nil
	}
	return rows, nil
})

var chargeGoods = sync.OnceValues(func() (map[uint32][][]uint32, error) {
	rows, err := gamedata.Table[chargeGoodsRow]("pay_data_display")
	if err != nil {
		return nil, err
	}
	goods := make(map[uint32][][]uint32)
	for id, row := range rows {
		if row.ExtraService != chargeServiceGoods {
			continue
		}
		var items [][]uint32
		if json.Unmarshal(row.ExtraServiceItem, &items) != nil || len(items) == 0 {
			continue
		}
		supported := true
		for _, item := range items {
			if len(item) < 2 || (item[0] != dropTypeSkin && item[0] != dropTypeSkinIllus) {
				supported = false
				break
			}
		}
		if supported {
			goods[id] = items
		}
	}
	return goods, nil
})

func commanderIllus(ctx context.Context, queries *db.Queries, commanderID uint32) ([]uint32, uint32, error) {
	row, err := queries.GetCommanderIllus(ctx, commanderID)
	if err != nil {
		return nil, 0, err
	}
	var owned []uint32
	if json.Unmarshal([]byte(row.Illus), &owned) != nil {
		owned = nil
	}
	return owned, row.IllusDisplay, nil
}

func skinIllusInfo(ctx context.Context, queries *db.Queries, commanderID uint32) ([]*protobuf.SKIN_ILLUS, error) {
	owned, display, err := commanderIllus(ctx, queries, commanderID)
	if err != nil {
		return nil, err
	}
	if len(owned) == 0 && display == 0 {
		return nil, nil
	}
	return []*protobuf.SKIN_ILLUS{{Id: proto.Uint32(display), IllusList: owned}}, nil
}

func (tx *Tx) addSkinIllus(ids ...uint32) error {
	owned, _, err := commanderIllus(tx.ctx, tx.Queries, tx.commanderID)
	if err != nil {
		return err
	}
	changed := false
	for _, id := range ids {
		if !slices.Contains(owned, id) {
			owned = append(owned, id)
			changed = true
		}
	}
	if !changed {
		return nil
	}
	data, err := json.Marshal(owned)
	if err != nil {
		return err
	}
	return tx.SetCommanderIllus(tx.ctx, db.SetCommanderIllusParams{Illus: string(data), ID: tx.commanderID})
}

func (game *Game) buyChargeGoods(client *connection.Client, shopID uint32) (bool, error) {
	goods, err := chargeGoods()
	if err != nil {
		return false, err
	}
	items, ok := goods[shopID]
	if !ok {
		return false, nil
	}
	illus, err := skinIllusConfigs()
	if err != nil {
		return false, err
	}
	var skins, cgs []uint32
	for _, item := range items {
		switch item[0] {
		case dropTypeSkin:
			if _, ok := shipSkins[item[1]]; !ok {
				return false, nil
			}
			skins = append(skins, item[1])
		case dropTypeSkinIllus:
			if _, ok := illus[item[1]]; !ok {
				return false, nil
			}
			cgs = append(cgs, item[1])
		}
	}
	if err := client.Send(&protobuf.SC_11502{Result: proto.Uint32(9999), PayId: proto.String(""), Url: proto.String(""), OrderSign: proto.String("")}); err != nil {
		return true, err
	}
	ctx := context.Background()
	err = game.tx(ctx, client, func(tx *Tx) error {
		for _, id := range skins {
			if err := tx.AddSkin(id); err != nil {
				return err
			}
		}
		if err := tx.addSkinIllus(cgs...); err != nil {
			return err
		}
		tx.push(&protobuf.SC_11503{ShopId: proto.Uint32(shopID), PayId: proto.String(""), Gem: proto.Uint32(0), GemFree: proto.Uint32(0)})
		return nil
	})
	if refused(err) {
		err = nil
	}
	if err == nil {
		logger.WithFields("Charge", logger.FieldValue("commander", client.CommanderID), logger.FieldValue("shop", shopID)).Info("skin or CG product granted without payment")
	}
	return true, err
}

func (game *Game) handleChangeCgPainting(client *connection.Client, req *protobuf.CS_11036) error {
	ctx := context.Background()
	owned, _, err := commanderIllus(ctx, game.DB.Queries, client.CommanderID)
	if err != nil {
		return err
	}
	id := req.GetId()
	if id != 0 && !slices.Contains(owned, id) {
		return client.Send(&protobuf.SC_11037{Result: result(errRefused)})
	}
	if err := game.DB.SetCommanderIllusDisplay(ctx, db.SetCommanderIllusDisplayParams{IllusDisplay: id, ID: client.CommanderID}); err != nil {
		return err
	}
	return client.Send(&protobuf.SC_11037{Result: result(nil)})
}
