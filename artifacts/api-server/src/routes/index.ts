import { Router, type IRouter } from "express";
import healthRouter from "./health";
import orahaiRouter from "./orahai";

const router: IRouter = Router();

router.use(healthRouter);
router.use(orahaiRouter);

export default router;
