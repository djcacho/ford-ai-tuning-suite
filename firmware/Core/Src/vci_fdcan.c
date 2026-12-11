#include "vci_fdcan.h"
#include <string.h>

extern uint8_t CDC_Transmit_FS(uint8_t *Buf, uint16_t Len);

static FDCAN_HandleTypeDef *s_hfdcan1 = NULL;
static FDCAN_HandleTypeDef *s_hfdcan2 = NULL;
static uint8_t s_fd_enabled = 1U;

static HAL_StatusTypeDef vci_start_bus(FDCAN_HandleTypeDef *hfdcan)
{
    if (hfdcan == NULL) {
        return HAL_ERROR;
    }
    HAL_FDCAN_ConfigGlobalFilter(
        hfdcan,
        FDCAN_ACCEPT_IN_RX_FIFO0,
        FDCAN_ACCEPT_IN_RX_FIFO0,
        FDCAN_FILTER_REMOTE,
        FDCAN_FILTER_REMOTE
    );
    if (HAL_FDCAN_ActivateNotification(hfdcan, FDCAN_IT_RX_FIFO0_NEW_MESSAGE, 0U) != HAL_OK) {
        return HAL_ERROR;
    }
    return HAL_FDCAN_Start(hfdcan);
}

HAL_StatusTypeDef VCI_FDCAN_Init(FDCAN_HandleTypeDef *hfdcan1, FDCAN_HandleTypeDef *hfdcan2)
{
    s_hfdcan1 = hfdcan1;
    s_hfdcan2 = hfdcan2;

    if (vci_start_bus(s_hfdcan1) != HAL_OK) {
        return HAL_ERROR;
    }
    if (s_hfdcan2 != NULL && vci_start_bus(s_hfdcan2) != HAL_OK) {
        return HAL_ERROR;
    }
    return HAL_OK;
}

HAL_StatusTypeDef VCI_FDCAN_SetFdMode(uint8_t enable_fd)
{
    s_fd_enabled = (enable_fd != 0U) ? 1U : 0U;
    if (s_hfdcan1 != NULL) {
        HAL_FDCAN_Stop(s_hfdcan1);
        s_hfdcan1->Init.FrameFormat = s_fd_enabled ? FDCAN_FRAME_FD_BRS : FDCAN_FRAME_CLASSIC;
        if (HAL_FDCAN_Init(s_hfdcan1) != HAL_OK) {
            return HAL_ERROR;
        }
        return vci_start_bus(s_hfdcan1);
    }
    return HAL_OK;
}

HAL_StatusTypeDef VCI_FDCAN_SendFrame(const VCI_UsbCanFrame_t *frame)
{
    FDCAN_TxHeaderTypeDef tx_header = {0};
    FDCAN_HandleTypeDef *active_bus = NULL;
    uint8_t payload[64] = {0};
    uint8_t len = 0U;

    if (frame == NULL || frame->sof != VCI_FRAME_SOF || frame->eof != VCI_FRAME_EOF) {
        return HAL_ERROR;
    }

    active_bus = (VCI_Mux_GetCurrentBus() == VCI_BUS_HSCAN_6_14) ? s_hfdcan1 : s_hfdcan2;
    if (active_bus == NULL) {
        active_bus = s_hfdcan1;
    }
    if (active_bus == NULL) {
        return HAL_ERROR;
    }

    len = (frame->dlc > 64U) ? 64U : frame->dlc;
    memcpy(payload, frame->data, len);

    tx_header.Identifier = frame->can_id;
    tx_header.IdType = (frame->flags & VCI_FLAG_EXTENDED_ID) ? FDCAN_EXTENDED_ID : FDCAN_STANDARD_ID;
    tx_header.TxFrameType = (frame->flags & VCI_FLAG_RTR) ? FDCAN_REMOTE_FRAME : FDCAN_DATA_FRAME;
    tx_header.DataLength = VCI_FDCAN_BytesToDlc(len);
    tx_header.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
    tx_header.BitRateSwitch = (frame->flags & VCI_FLAG_BRS) ? FDCAN_BRS_ON : FDCAN_BRS_OFF;
    tx_header.FDFormat = ((frame->flags & VCI_FLAG_IS_FD) && s_fd_enabled) ? FDCAN_FD_CAN : FDCAN_CLASSIC_CAN;
    tx_header.TxEventFifoControl = FDCAN_NO_TX_EVENTS;
    tx_header.MessageMarker = 0U;

    return HAL_FDCAN_AddMessageToTxFifoQ(active_bus, &tx_header, payload);
}

void VCI_FDCAN_RxFifo0Callback(FDCAN_HandleTypeDef *hfdcan, uint32_t RxFifo0ITs)
{
    FDCAN_RxHeaderTypeDef rx_header;
    VCI_UsbCanFrame_t usb_frame;

    if ((RxFifo0ITs & FDCAN_IT_RX_FIFO0_NEW_MESSAGE) == 0U) {
        return;
    }

    while (HAL_FDCAN_GetRxFifoFillLevel(hfdcan, FDCAN_RX_FIFO0) > 0U) {
        memset(&usb_frame, 0, sizeof(usb_frame));
        if (HAL_FDCAN_GetRxMessage(hfdcan, FDCAN_RX_FIFO0, &rx_header, usb_frame.data) != HAL_OK) {
            break;
        }

        usb_frame.sof = VCI_FRAME_SOF;
        usb_frame.eof = VCI_FRAME_EOF;
        usb_frame.can_id = rx_header.Identifier;
        usb_frame.dlc = VCI_FDCAN_DlcToBytes(rx_header.DataLength);
        usb_frame.flags = 0U;

        if (rx_header.IdType == FDCAN_EXTENDED_ID) {
            usb_frame.flags |= VCI_FLAG_EXTENDED_ID;
        }
        if (rx_header.RxFrameType == FDCAN_REMOTE_FRAME) {
            usb_frame.flags |= VCI_FLAG_RTR;
        }
        if (rx_header.FDFormat == FDCAN_FD_CAN) {
            usb_frame.flags |= VCI_FLAG_IS_FD;
        }
        if (rx_header.BitRateSwitch == FDCAN_BRS_ON) {
            usb_frame.flags |= VCI_FLAG_BRS;
        }

        CDC_Transmit_FS((uint8_t *)&usb_frame, VCI_FRAME_SIZE);
    }
}

uint8_t VCI_FDCAN_DlcToBytes(uint32_t hal_dlc)
{
    switch (hal_dlc) {
        case FDCAN_DLC_BYTES_0:  return 0U;
        case FDCAN_DLC_BYTES_1:  return 1U;
        case FDCAN_DLC_BYTES_2:  return 2U;
        case FDCAN_DLC_BYTES_3:  return 3U;
        case FDCAN_DLC_BYTES_4:  return 4U;
        case FDCAN_DLC_BYTES_5:  return 5U;
        case FDCAN_DLC_BYTES_6:  return 6U;
        case FDCAN_DLC_BYTES_7:  return 7U;
        case FDCAN_DLC_BYTES_8:  return 8U;
        case FDCAN_DLC_BYTES_12: return 12U;
        case FDCAN_DLC_BYTES_16: return 16U;
        case FDCAN_DLC_BYTES_20: return 20U;
        case FDCAN_DLC_BYTES_24: return 24U;
        case FDCAN_DLC_BYTES_32: return 32U;
        case FDCAN_DLC_BYTES_48: return 48U;
        case FDCAN_DLC_BYTES_64: return 64U;
        default: return 8U;
    }
}

uint32_t VCI_FDCAN_BytesToDlc(uint8_t len)
{
    if (len <= 8U)  { return ((uint32_t)len << 16U); }
    if (len <= 12U) { return FDCAN_DLC_BYTES_12; }
    if (len <= 16U) { return FDCAN_DLC_BYTES_16; }
    if (len <= 20U) { return FDCAN_DLC_BYTES_20; }
    if (len <= 24U) { return FDCAN_DLC_BYTES_24; }
    if (len <= 32U) { return FDCAN_DLC_BYTES_32; }
    if (len <= 48U) { return FDCAN_DLC_BYTES_48; }
    return FDCAN_DLC_BYTES_64;
}
